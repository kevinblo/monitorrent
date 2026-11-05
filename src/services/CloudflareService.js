app.factory('CloudflareService', function ($http) {
    var baseUrl = function (tracker) {
        return '/api/trackers/' + encodeURIComponent(tracker) + '/cloudflare';
    };

    return {
        start: function (tracker) {
            return $http.post(baseUrl(tracker));
        },
        status: function (tracker, sessionId) {
            return $http.get(baseUrl(tracker) + '/' + sessionId);
        },
        input: function (tracker, sessionId, event) {
            return $http.post(baseUrl(tracker) + '/' + sessionId + '/input', event);
        },
        cancel: function (tracker, sessionId) {
            return $http.delete(baseUrl(tracker) + '/' + sessionId);
        },
        frameUrl: function (tracker, sessionId, version) {
            return baseUrl(tracker) + '/' + sessionId + '/frame?t=' + version;
        },
        saveCookie: function (tracker, data) {
            return $http.post('/api/trackers/' + encodeURIComponent(tracker) + '/cloudflare-cookie', data);
        }
    };
});
