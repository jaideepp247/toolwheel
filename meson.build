project('toolwheel',
  version: '0.1.0',
  license: 'GPL-3.0-or-later',
  meson_version: '>= 1.0',
)

app_id = 'io.github.jaideepp247.Toolwheel'
python = import('python').find_installation('python3')
gnome = import('gnome')

prefix = get_option('prefix')
bindir = prefix / get_option('bindir')
datadir = prefix / get_option('datadir')
pkgdatadir = datadir / meson.project_name()

# Python package (includes style.css) goes to a private dir, put on sys.path by the launcher.
install_subdir('src/toolwheel',
  install_dir: pkgdatadir,
  exclude_directories: ['__pycache__', 'core/__pycache__', 'operations/__pycache__', 'ui/__pycache__'],
)

configure_file(
  input: 'toolwheel.in',
  output: 'toolwheel',
  configuration: {'PKGDATADIR': pkgdatadir},
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

desktop = configure_file(
  input: 'data' / app_id + '.desktop.in',
  output: app_id + '.desktop',
  configuration: {'BINDIR': bindir},
  install: true,
  install_dir: get_option('datadir') / 'applications',
)

install_data('data' / app_id + '.metainfo.xml', install_dir: get_option('datadir') / 'metainfo')
install_data('data/icons' / app_id + '.svg',
  install_dir: get_option('datadir') / 'icons/hicolor/scalable/apps')
install_data('data/icons' / app_id + '-symbolic.svg',
  install_dir: get_option('datadir') / 'icons/hicolor/symbolic/apps')

configure_file(
  input: 'data' / app_id + '.service.in',
  output: app_id + '.service',
  configuration: {'BINDIR': bindir},
  install: true,
  install_dir: get_option('datadir') / 'dbus-1/services',
)

configure_file(
  input: 'data' / app_id + '-autostart.desktop.in',
  output: app_id + '-autostart.desktop',
  configuration: {'BINDIR': bindir},
  install: get_option('autostart'),
  install_dir: get_option('sysconfdir') / 'xdg/autostart',
)

if get_option('gnome_shell_extension')
  install_subdir('extensions/gnome-shell/toolwheel@jaideepp247.github.io',
    install_dir: get_option('datadir') / 'gnome-shell/extensions')
endif

if get_option('nautilus_extension')
  install_data('extensions/nautilus/toolwheel-nautilus.py',
    install_dir: get_option('datadir') / 'nautilus-python/extensions')
endif

desktop_validate = find_program('desktop-file-validate', required: false)
if desktop_validate.found()
  test('desktop-file', desktop_validate, args: [desktop])
endif
appstream = find_program('appstreamcli', required: false)
if appstream.found()
  test('metainfo', appstream,
    args: ['validate', '--no-net', meson.current_source_dir() / 'data' / app_id + '.metainfo.xml'])
endif

gnome.post_install(gtk_update_icon_cache: true, update_desktop_database: true)
