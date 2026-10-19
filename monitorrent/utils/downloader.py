from email.message import Message
from email.utils import collapse_rfc2231_value

import requests


def _parse_header(value):
    # cgi.parse_header replacement: the cgi module was removed in Python 3.13
    message = Message()
    message['content-type'] = value
    params = message.get_params()
    return params[0][0], {k: collapse_rfc2231_value(v) for k, v in params[1:]}


def download(request, **kwargs):
    if isinstance(request, requests.PreparedRequest):
        response = requests.session().send(request, **kwargs)
    else:
        response = requests.get(request, **kwargs)
    if response.status_code == 200:
        filename = None
        if 'content-disposition' in response.headers:
            content_disposition = response.headers['content-disposition']
            t, params = _parse_header(content_disposition)
            if t == 'attachment' and 'filename' in params:
                filename = params['filename']

        return response, filename
    else:
        return response, None
