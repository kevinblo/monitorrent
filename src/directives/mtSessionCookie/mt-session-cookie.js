app.controller('SessionCookieDialogController', function ($scope, $mdDialog, $http, tracker, sessionCookie) {
    $scope.tracker = tracker;
    $scope.info = sessionCookie;
    $scope.cookie = '';
    $scope.loading = false;
    $scope.error = null;

    $scope.save = function () {
        if (!$scope.cookie) {
            $scope.error = 'Cookie value is required.';
            return;
        }
        $scope.loading = true;
        $scope.error = null;
        $http.post('/api/trackers/' + encodeURIComponent(tracker) + '/session-cookie', {cookie: $scope.cookie})
            .then(function () {
                $mdDialog.hide();
            }, function (response) {
                $scope.loading = false;
                $scope.error = (response.data && (response.data.description || response.data.title)) ||
                    'Failed to save the session cookie';
            });
    };

    $scope.cancel = function () {
        $mdDialog.cancel();
    };
});
