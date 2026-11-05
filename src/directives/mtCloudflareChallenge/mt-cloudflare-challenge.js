app.controller('CloudflareChallengeDialogController', function ($scope, $mdDialog, $interval, $timeout,
                                                               CloudflareService, tracker) {
    $scope.tracker = tracker;
    $scope.status = 'starting';
    $scope.error = null;
    $scope.inputError = null;
    $scope.frameUrl = null;
    $scope.width = 1024;
    $scope.height = 768;
    $scope.inputCount = 0;

    var terminalStatuses = ['solved', 'not_needed', 'expired', 'failed', 'cancelled'];

    var sessionId = null;
    var pollPromise = null;
    var frameVersion = 0;

    var refreshFrame = function () {
        if (!sessionId) {
            return;
        }
        $scope.frameUrl = CloudflareService.frameUrl(tracker, sessionId, frameVersion++);
    };

    var stopPolling = function () {
        if (pollPromise) {
            $interval.cancel(pollPromise);
            pollPromise = null;
        }
    };

    var finish = function () {
        stopPolling();
        $timeout(function () {
            $mdDialog.hide();
        }, 700);
    };

    var pollStatus = function () {
        if (!sessionId) {
            return;
        }
        CloudflareService.status(tracker, sessionId).then(function (response) {
            var data = response.data;
            $scope.status = data.status;
            $scope.error = data.error || null;
            $scope.inputCount = data.input_count || 0;
            if (data.width) {
                $scope.width = data.width;
            }
            if (data.height) {
                $scope.height = data.height;
            }
            if (data.has_frame) {
                refreshFrame();
            }
            if (data.status === 'solved' || data.status === 'not_needed') {
                finish();
            } else if (data.status === 'expired' || data.status === 'failed' || data.status === 'cancelled') {
                stopPolling();
            }
        }, function (response) {
            stopPolling();
            $scope.status = 'failed';
            $scope.error = (response.data && response.data.title) || 'Status request failed';
        });
    };

    CloudflareService.start(tracker).then(function (response) {
        sessionId = response.data.session_id;
        $scope.status = response.data.status;
        if (response.data.width) {
            $scope.width = response.data.width;
        }
        if (response.data.height) {
            $scope.height = response.data.height;
        }
        if (response.data.has_frame) {
            refreshFrame();
        }
        pollPromise = $interval(pollStatus, 500);
    }, function (response) {
        $scope.status = 'failed';
        $scope.error = (response.data && (response.data.description || response.data.title)) ||
            'Failed to start Cloudflare check';
    });

    var cancelSession = function () {
        stopPolling();
        if (sessionId) {
            CloudflareService.cancel(tracker, sessionId);
            sessionId = null;
        }
    };

    var post = function (event) {
        if (!sessionId || terminalStatuses.indexOf($scope.status) !== -1) {
            return;
        }
        CloudflareService.input(tracker, sessionId, event).then(function () {
            $scope.inputError = null;
        }, function () {
            $scope.inputError = 'The server did not accept the input event';
        });
    };

    $scope.click = function (event) {
        var element = event.currentTarget || event.target;
        var rect = element.getBoundingClientRect();
        if (element && element.focus) {
            try {
                element.focus({preventScroll: true});
            } catch (e) {
                element.focus();
            }
        }
        if (!rect.width || !rect.height) {
            return;
        }
        var x = (event.clientX - rect.left) / rect.width * $scope.width;
        var y = (event.clientY - rect.top) / rect.height * $scope.height;
        if (x < 0 || y < 0 || x > $scope.width || y > $scope.height) {
            return;
        }
        post({type: 'click', x: x, y: y});
    };

    $scope.keydown = function (event) {
        if (!event.key) {
            return;
        }
        event.preventDefault();
        post({type: 'key', key: event.key});
    };

    $scope.scroll = function (event) {
        post({type: 'scroll', delta_y: event.deltaY});
    };

    $scope.cancel = function () {
        cancelSession();
        $mdDialog.cancel();
    };

    $scope.$on('$destroy', cancelSession);
});

app.directive('mtCloudflareWheel', function () {
    return {
        restrict: 'A',
        link: function (scope, element) {
            element.on('wheel', function (event) {
                event.preventDefault();
                var originalEvent = event.originalEvent || event;
                scope.$apply(function () {
                    scope.scroll(originalEvent);
                });
            });
        }
    };
});
