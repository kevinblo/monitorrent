from builtins import str
from builtins import range
from builtins import object
import abc
import os
import vcr
import vcr.cassette
import vcr.stubs
import functools
import inspect
import zlib
from unittest import TestCase
from mock import Mock
from sqlalchemy import Table, MetaData
from sqlalchemy.pool import StaticPool
from monitorrent.db import init_db_engine, create_db, close_db, DBSession, get_engine
from monitorrent.upgrade_manager import call_ugprades, MonitorrentOperations, MigrationContext
from monitorrent.plugins.trackers import Topic
from monitorrent.rest import create_api, AuthMiddleware
import itertools
from falcon.testing import create_environ, StartResponseMock
from future.utils import with_metaclass

tests_dir = os.path.dirname(os.path.realpath(__file__))
httpretty_dir = os.path.join(tests_dir, 'httprety')
cassette_library_dir = os.path.join(tests_dir, "cassettes")



def _decode_recorded_response(response):
    """
    Cassettes were recorded with raw gzip/deflate bodies. vcrpy's response stub
    is not decoded by urllib3 2.x, so the app got compressed bytes (and urllib3 2
    also enforces the recorded Content-Length). Decode the body right before the
    stub is built - after cassette hooks, which expect the compressed body - and
    fix the headers, so replay looks like an uncompressed response.
    """
    headers = response.get('headers') or {}
    encoding_keys = [k for k in headers if k.lower() == 'content-encoding']
    if not encoding_keys:
        return response
    data = response['body']['string']
    encoding = headers[encoding_keys[0]][0].lower()
    if not data or encoding not in ('gzip', 'deflate'):
        return response
    try:
        data = zlib.decompress(data, 16 + zlib.MAX_WBITS if encoding == 'gzip' else zlib.MAX_WBITS)
    except zlib.error:
        # body was stored already decoded
        return response
    headers = {k: v for k, v in headers.items() if k.lower() not in ('content-encoding', 'content-length')}
    headers['content-length'] = [str(len(data))]
    return dict(response, headers=headers, body=dict(response['body'], string=data))


_vcr_response_init = vcr.stubs.VCRHTTPResponse.__init__


def _vcr_response_init_decoded(self, recorded_response, *args, **kwargs):
    _vcr_response_init(self, _decode_recorded_response(recorded_response), *args, **kwargs)


vcr.stubs.VCRHTTPResponse.__init__ = _vcr_response_init_decoded


test_vcr = vcr.VCR(
    cassette_library_dir=cassette_library_dir,
    record_mode="once"
)


def use_vcr(func=None, **kwargs):
    if func is None:
        # When called with kwargs, e.g. @use_vcr(inject_cassette=True)
        return functools.partial(use_vcr, **kwargs)
    if 'path' not in kwargs:
        module = func.__module__.split('tests.')[-1].split('.')[-1]
        class_name = inspect.stack()[1][3]
        cassette_name = '.'.join([module, class_name, func.__name__])
        kwargs.setdefault('path', cassette_name)
    return test_vcr.use_cassette(**kwargs)(func)


class DbTestCase(TestCase):
    def setUp(self):
        init_db_engine("sqlite://", echo=False,
                       connect_args={'check_same_thread': False},
                       poolclass=StaticPool)
        create_db()
        self.engine = get_engine()

    def tearDown(self):
        close_db()
        self.engine = None

    def has_table(self, table_name):
        with self.engine.connect() as c:
            return self.engine.dialect.has_table(c, table_name)


class TimeMock(Mock):
    value = 100
    triggers = []

    def time(self):
        return self.value

    def sleep(self, value):
        self.value += value
        for t, f in self.triggers:
            if self.value >= t:
                f()

    def call_on(self, trigger, func):
        self.triggers.append((trigger, func))


class ReadContentMixin(object):
    @staticmethod
    def read_content(file_name, mode='r', encoding=None):
        path = os.path.join(tests_dir, file_name)
        if encoding is None:
            with open(path, mode) as f:
                return f.read()
        # codecs.open decoded without newline translation; newline='' keeps \r\n in fixtures as is
        with open(path, mode.replace('b', ''), encoding=encoding, newline='') as f:
            return f.read()

    @staticmethod
    def read_httpretty_content(file_name, mode='r', encoding=None):
        return ReadContentMixin.read_content(os.path.join(u'httprety', file_name), mode, encoding)

    @staticmethod
    def get_httpretty_filename(file_name):
        return os.path.join(tests_dir, u'httprety', file_name)


class TestGetCurrentVersionMeta(type):
    def __new__(mcs, name, bases, attrs):
        """
        :type mcs: UpgradeTestCase
        """

        def gen_test(version):
            def test(self):
                self.get_current_version_test(version)
            return test

        if 'versions' in attrs and len(attrs['versions']) > 0:
            for v in range(0, len(attrs['versions'])):
                test_name = "test_get_current_version_%s" % v
                attrs[test_name] = gen_test(v)
        return type.__new__(mcs, name, bases, attrs)


class UpgradeTestCase(with_metaclass(TestGetCurrentVersionMeta, DbTestCase)):
    versions = []

    @abc.abstractmethod
    def upgrade_func(self, engine, operation_factory):
        """
        """

    def setUp(self):
        init_db_engine("sqlite:///:memory:", echo=False)
        self.engine = get_engine()

    @staticmethod
    def operation_factory(session=None):
        if session is None:
            session = DBSession()
        migration_context = MigrationContext.configure(session)
        return MonitorrentOperations(session, migration_context)

    @staticmethod
    def copy(table, metadata):
        return Table(table.name, metadata, *[c.copy() for c in table.columns])

    def assertTable(self, expected_table):
        """
        :type expected_table: Table
        """
        m = MetaData(self.engine)
        table = Table(expected_table.name, m, autoload=True)
        self.assertEqual(len(expected_table.columns), len(table.columns))

        for column_name in list(expected_table.columns.keys()):
            self.assertTrue(column_name in table.columns, 'Can\'t find column {0} in table {1}'
                            .format(column_name, table.name))
            expected_column = expected_table.columns[column_name]
            column = table.columns[column_name]
            self.assertEqual(expected_column.primary_key, column.primary_key)
            self.assertEqual(expected_column.nullable, column.nullable)
            self.assertEqual(str(expected_column.type), str(column.type))

    def _test_empty_db_test(self):
        self._upgrade()
        m = MetaData()
        m.reflect(self.engine)
        self.assertEqual(0, len(m.tables))

    def get_current_version_test(self, version):
        if hasattr(self, '_get_current_version'):
            tables = self.versions[version]
            tables[0].metadata.create_all(self.engine)
            self.assertEqual(version, self._get_current_version())
        else:
            self.skipTest('_get_current_version is not specified')

    def _upgrade(self):
        call_ugprades([self.upgrade_func])

    def _upgrade_from(self, topics, version):
        """
        :type topics: list[list] | None
        :type version: int
        """
        tables = self.versions[0 if version < 0 else version]
        tables[0].metadata.create_all(self.engine)
        if topics is not None:
            for i in reversed(list(range(len(topics)))):
                table = tables[i]
                table_topics = topics[i]
                for topic in table_topics:
                    self.engine.execute(table.insert(), topic)

        self._upgrade()

        for table in tables:
            self.assertTrue(self.has_table(table.name))

        for table in self.versions[-1]:
            self.assertTable(table)


class TestBase(TestCase):
    """
    Port of falcon.testing.TestBase that was removed in falcon 2.0:
    the rest tests rely on its srmock / simulate_request / test_route contract
    """

    def setUp(self):
        super(TestBase, self).setUp()
        self._id = itertools.count(0)
        self.srmock = StartResponseMock()
        self.test_route = '/{0}'.format(next(self._id))

    def simulate_request(self, path, decode=None, **kwargs):
        if not path:
            path = '/'

        result = self.api(create_environ(path=path, **kwargs), self.srmock)

        if decode is not None:
            if not result:
                return ''

            return result[0].decode(decode)

        return result


class RestTestBase(TestBase):
    @classmethod
    def setUpClass(cls):
        super(RestTestBase, cls).setUpClass()
        AuthMiddleware.init('secret!', 'monitorrent', None)
        cls.auth_token_verified = '.'.join(
            ['eyJhbGciOiJIUzUxMiJ9',
             'Im1vbml0b3JyZW50Ig',
             'So4ED3ZokC6EqLKSnN9DqJVU5b4bZ2pLO_uUyS4jayhhkVkO4Z7YYCRYsenP_kvJFteAgk_fGsYF6lsj0UCshA'])
        cls.auth_token_tampared = '.'.join(
            ['eyJhbGciOiJIUzUxMiJ9',
             'Im1vbml0b3JyZW50Ic',
             'So4ED3ZokC6EqLKSnN9DqJVU5b4bZ2pLO_uUyS4jayhhkVkO4Z7YYCRYsenP_kvJFteAgk_fGsYF6lsj0UCshA'])

    def setUp(self, disable_auth=True):
        super(RestTestBase, self).setUp()
        self.api = create_api(disable_auth=disable_auth)

    def get_cookie(self, modify=False):
        token = self.auth_token_tampared if modify else self.auth_token_verified
        if modify:
            token = token
        return AuthMiddleware.cookie_name + '=' + token + '; HttpOnly; Path=/'
