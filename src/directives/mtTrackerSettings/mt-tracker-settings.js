app.directive('mtTrackerSettings', function ($compile, $mdDialog, TrackersService) {
    return {
        restrict: 'E',
        templateUrl: 'directives/mtTrackerSettings/mtTrackerSettings.html',
        link: function (scope, element, attributes) {
            TrackersService.trackers().then(function (data) {
                scope.tracker = _.findWhere(data.data, {name: attributes.tracker});
            }).then(function () {
                TrackersService.load(scope.tracker.name).then(function (data) {
                    if (Object.keys(data.data.settings).length > 0) {
                        data.data.settings = angular.extend({}, data.data.settings, {'password': '******'});
                    }
                    scope.tracker.settings = data.data.settings;
                    scope.tracker.can_check = data.data.can_check;
                    scope.tracker.cloudflare = data.data.cloudflare;
                    scope.tracker.cloudflare_cookie = data.data.cloudflare_cookie;
                    scope.tracker.session_cookie = data.data.session_cookie;
                });
            });

            scope.save = function (client, credentials) {
                TrackersService.save(client, credentials);
            };

            scope.check = function (client) {
                TrackersService.check(client);
            };

            scope.cloudflareCheck = function (ev) {
                $mdDialog.show({
                    controller: 'CloudflareChallengeDialogController',
                    templateUrl: 'directives/mtCloudflareChallenge/mt-cloudflare-dialog.html',
                    parent: angular.element(document.body),
                    targetEvent: ev,
                    clickOutsideToClose: false,
                    locals: {
                        tracker: scope.tracker.name
                    }
                }).then(function () {
                    scope.check(scope.tracker.name);
                }, function () {
                });
            };

            scope.sessionCookie = function (ev) {
                $mdDialog.show({
                    controller: 'SessionCookieDialogController',
                    templateUrl: 'directives/mtSessionCookie/mt-session-cookie-dialog.html',
                    parent: angular.element(document.body),
                    targetEvent: ev,
                    clickOutsideToClose: false,
                    locals: {
                        tracker: scope.tracker.name,
                        sessionCookie: scope.tracker.session_cookie
                    }
                }).then(function () {
                    scope.check(scope.tracker.name);
                }, function () {
                });
            };

            scope.cloudflareCookie = function (ev) {
                $mdDialog.show({
                    controller: 'CloudflareCookieDialogController',
                    templateUrl: 'directives/mtCloudflareChallenge/mt-cloudflare-cookie-dialog.html',
                    parent: angular.element(document.body),
                    targetEvent: ev,
                    clickOutsideToClose: false,
                    locals: {
                        tracker: scope.tracker.name
                    }
                }).then(function () {
                    scope.check(scope.tracker.name);
                }, function () {
                });
            };
        }
    };
});
