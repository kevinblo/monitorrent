var fs = require('fs');
var path = require('path');

var gulp = require('gulp');
var jshint = require('gulp-jshint');
var concat = require('gulp-concat');
var sourcemaps = require('gulp-sourcemaps');
var less = require('gulp-less');
var preprocess = require('gulp-preprocess');
var zip = require('gulp-zip');
var rename = require('gulp-rename');
var ngAnnotate = require('gulp-ng-annotate');
var uglify = require('gulp-uglify');
var git = require('git-rev');
var htmlmin = require('gulp-htmlmin');
var templateCache = require('gulp-angular-templatecache');
var addStream = require('add-stream');

var pkg = require('./package.json');

var paths = {
  scripts: ['./src/**/*.js'],
  index_pages: ['./src/*.html'],
  templates: ['./src/**/*.html', '!./src/*.html'],
  statics: ['./src/**/*.svg', './src/**/*.png', './src/favicon.ico'],
  styles: ['./src/**/*.less'],
  dest: 'webapp',
  release: 'dist'
};

// gulp 5 reads files as utf8 by default, binary files (png, ico, zip content) must be copied as is
var binary = { encoding: false };

function clean(cb) {
  fs.rmSync(paths.dest, { recursive: true, force: true });
  cb();
}

function cleanRelease(cb) {
  fs.rmSync(paths.release, { recursive: true, force: true });
  cb();
}

function lint() {
  return gulp.src(paths.scripts)
    .pipe(jshint())
    .pipe(jshint.reporter('default'));
}

function prepareTemplates() {
  return gulp.src(paths.templates)
    .pipe(htmlmin({collapseWhitespace: true}))
    // templatecache 3 on gulp 5 builds keys as '/controllers/...', but templateUrl in the app is
    // 'controllers/...': without the strip every partial misses the cache and 404s on the server
    .pipe(templateCache({module: 'monitorrent', transformUrl: function (url) { return url.replace(/^\/+/, ''); }}));
}

function scripts(cb) {
  git.long(function (rev) {
    gulp.src(paths.scripts)
      .pipe(addStream.obj(prepareTemplates()))
      .pipe(sourcemaps.init())
        .pipe(ngAnnotate())
        .pipe(concat(pkg.name + '.js'))
        .pipe(preprocess({
          context: { VERSION: pkg.version, COMMIT_HASH: rev }
        }))
        .pipe(uglify())
      .pipe(sourcemaps.write('.'))
      .pipe(gulp.dest(path.join(paths.dest, 'scripts')))
      .on('end', cb)
      .on('error', cb);
  });
}

function copy() {
  return gulp.src(paths.statics, Object.assign({base: './src'}, binary))
    .pipe(gulp.dest(paths.dest));
}

function templates() {
  return prepareTemplates()
    .pipe(gulp.dest(paths.dest));
}

function styles() {
  return gulp.src(paths.styles)
    .pipe(less())
    .pipe(concat(pkg.name + '.css'))
    .pipe(gulp.dest(path.join(paths.dest, 'styles')));
}

function preprocessIndexHtmlTpl(mode, cb) {
  git.long(function (rev) {
    gulp.src(['./src/index.html'])
      .pipe(preprocess({
        context: { VERSION: pkg.version, MODE: mode, COMMIT_HASH: rev }
      }))
      .pipe(rename(mode + '.html'))
      .pipe(gulp.dest(paths.dest))
      .on('end', cb)
      .on('error', cb);
  });
}

function copyIndexHtml(cb) {
  preprocessIndexHtmlTpl('index', cb);
}

function copyLoginHtml(cb) {
  preprocessIndexHtmlTpl('login', cb);
}

var copyIndex = gulp.parallel(copyIndexHtml, copyLoginHtml);

var build = gulp.series(clean, lint, gulp.parallel(scripts, copy, styles, copyIndex));

function watch() {
  gulp.watch(paths.statics, copy);
  gulp.watch(paths.scripts.concat(paths.templates), scripts);
  gulp.watch(paths.styles, styles);
  gulp.watch(paths.index_pages, copyIndex);
}

function copyPython() {
  return gulp.src(['./**/*.py', '!./tests*/**/*.*', '!./venv/**/*.*', '!./node_modules/**/*.*',
                   '!./' + paths.release + '/**/*.py'])
    .pipe(gulp.dest(paths.release));
}

function copyWebapp() {
  return gulp.src([path.join(paths.dest, '**/*.*'), '!./**/*.map'], binary)
    .pipe(gulp.dest(path.join(paths.release, paths.dest)));
}

function copyDesc() {
  return gulp.src(['./package.json', './README.md', './requirements.txt'])
    .pipe(gulp.dest(paths.release));
}

var dist = gulp.series(cleanRelease, gulp.parallel(copyPython, gulp.series(build, copyWebapp), copyDesc));

function release() {
  return gulp.src([paths.release + '/**/*.*'], binary)
    .pipe(zip(pkg.name + '-' + pkg.version + '.zip'))
    .pipe(gulp.dest('.'));
}

exports.clean = clean;
exports.jshint = lint;
exports.templateCache = templates;
exports.watch = gulp.series(build, watch);
exports.dist = dist;
exports.release = gulp.series(dist, release);
exports.default = build;
