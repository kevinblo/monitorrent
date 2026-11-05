app.controller('CloudflareCookieDialogController', function ($scope, $mdDialog, CloudflareService, tracker) {
    $scope.tracker = tracker;
    $scope.cfClearance = '';
    $scope.cfBm = '';
    $scope.userAgent = navigator.userAgent || '';
    $scope.acceptLanguage = navigator.language || '';
    $scope.loading = false;
    $scope.error = null;

    $scope.save = function () {
        if (!$scope.cfClearance || !$scope.userAgent) {
            $scope.error = 'cf_clearance and User-Agent are required.';
            return;
        }

        $scope.loading = true;
        $scope.error = null;
        CloudflareService.saveCookie(tracker, {
            cf_clearance: $scope.cfClearance,
            cf_bm: $scope.cfBm,
            user_agent: $scope.userAgent,
            accept_language: $scope.acceptLanguage
        }).then(function (response) {
            var data = response.data || {};
            if (data.login_ok) {
                $mdDialog.hide();
            } else {
                $scope.loading = false;
                $scope.error = 'Cookie saved, but login failed: ' + (data.login || 'unknown');
            }
        }, function (response) {
            $scope.loading = false;
            $scope.error = (response.data && (response.data.description || response.data.title)) ||
                'Failed to save Cloudflare cookie';
        });
    };

    $scope.cancel = function () {
        $mdDialog.cancel();
    };
});
