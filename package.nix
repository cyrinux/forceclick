{ lib
, stdenv
, python3
, gtk4
, libadwaita
, gtk4-layer-shell
, libsoup_3
, glib-networking
, gobject-introspection
, wrapGAppsHook4
}:
let
  python = python3.withPackages (ps: [ ps.pygobject3 ]);
in
stdenv.mkDerivation {
  pname = "forceclick";
  version = "0.6.0";
  src = lib.cleanSource ./.;

  nativeBuildInputs = [ gobject-introspection wrapGAppsHook4 ];
  # libsoup + glib-networking: translate/define over HTTPS (HTTP/2).
  buildInputs = [ gtk4 libadwaita gtk4-layer-shell libsoup_3 glib-networking python ];

  makeFlags = [ "PREFIX=$(out)" ];
  doCheck = true;
  postCheck = ''
    PYTHONPATH=menu PYTHONDONTWRITEBYTECODE=1 \
      ${python.interpreter} -m unittest discover -s menu/tests
  '';

  # The daemon (C) and forceclick-menu (Python, GTK popup), run on a deep press.
  postInstall = ''
    mkdir -p $out/share/forceclick
    # Python package only: no bytecode cache, no stray test or tool files.
    cp -r menu/forceclick_menu $out/share/forceclick/
    find $out/share/forceclick -name __pycache__ -prune -exec rm -rf {} +
    install -Dm755 menu/forceclick-menu $out/bin/forceclick-menu
    substituteInPlace $out/bin/forceclick-menu \
      --replace-fail "#!/usr/bin/env python3" "#!${python.interpreter}"
  '';

  # Only the menu needs the GTK environment, not the C daemon.
  # gtk4-layer-shell must load before libwayland-client, which Python cannot
  # arrange through gi alone (forceclick-menu strips it for its children).
  # GL renderer: Vulkan init probes every Mesa driver (radv, panvk, anv) and
  # logs each failure on every press. No portals: the menu uses none, and
  # GTK's Inhibit probe fails on this portal setup.
  dontWrapGApps = true;
  postFixup = ''
    wrapGApp $out/bin/forceclick-menu \
      --prefix LD_PRELOAD : ${gtk4-layer-shell}/lib/libgtk4-layer-shell.so \
      --set GSK_RENDERER gl \
      --set GDK_DEBUG no-portals \
      --prefix PYTHONPATH : $out/share/forceclick
  '';

  meta = {
    description = "Force click (deep press) for haptic pressure-pad trackpads";
    license = lib.licenses.isc;
    platforms = lib.platforms.linux;
    mainProgram = "forceclick";
  };
}
