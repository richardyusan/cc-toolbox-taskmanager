"""Starts Task Manager inside the APK. taskmanager.py and the tm_*.py modules are the same files as in Termux: they are unpacked from the
assets, because the collector is a separate Python process (as root, through su) and needs real files."""
import io, json, os, py_compile, shutil, sys, time, warnings, zipfile


def pasang(aset, data, abi, cap):
    """Unpacks the app and a standard library for the collector; again only after an update of the APK."""
    akar = os.path.join(data, "tm")
    tanda = os.path.join(akar, "version")
    try:
        with open(tanda) as f:
            if f.read() == cap:
                return akar
    except OSError:
        pass
    baru = akar + ".new"
    shutil.rmtree(baru, ignore_errors=True)
    pustaka = os.path.join(baru, "py/lib/python%d.%d" % sys.version_info[:2])
    dinamis = os.path.join(pustaka, "lib-dynload")
    os.makedirs(dinamis)
    for n in ("stdlib-common.imy", f"stdlib-{abi}.imy"):
        with zipfile.ZipFile(io.BytesIO(bytes(aset.baca("chaquopy/" + n)))) as z:
            z.extractall(dinamis if abi in n else pustaka)
    for n in aset.daftar(f"chaquopy/bootstrap-native/{abi}"):
        if n.endswith(".so"):
            with open(os.path.join(dinamis, n), "wb") as f:
                f.write(bytes(aset.baca(f"chaquopy/bootstrap-native/{abi}/{n}")))
    for n in aset.daftar("tm"):
        p = os.path.join(baru, n)
        with open(p, "wb") as f:
            f.write(bytes(aset.baca("tm/" + n)))
    shutil.rmtree(akar, ignore_errors=True)
    os.rename(baru, akar)
    for n in os.listdir(akar):
        if n.endswith(".py"):
            py_compile.compile(os.path.join(akar, n), doraise=True)
    with open(tanda, "w") as f:                           # last: an interrupted start unpacks again
        f.write(cap)
    return akar


def jalan(jendela, data, lib, abi, cap):
    rumah = os.path.join(data, "home")
    simpan = os.path.join(rumah, ".cache/cc-taskmanager")
    os.makedirs(simpan, exist_ok=True)
    sys.stdout = sys.stderr = open(os.path.join(simpan, "log.txt"), "w", buffering=1, encoding="utf-8", errors="replace")
    print(time.strftime("== %F %T"), "start, version", cap, "pid", os.getpid())
    warnings.simplefilter("ignore", ResourceWarning)      # Chaquopy switches these on
    akar = pasang(jendela, data, abi, cap)
    sys.executable = os.path.join(lib, "libtmpython.so")
    lingkungan = {"PYTHONHOME": os.path.join(akar, "py"), "PYTHONUTF8": "1", "LD_LIBRARY_PATH": lib}
    os.environ.update(lingkungan, TM_HOME=rumah, TM_HOST="Task Manager", TM_BATTERY=os.path.join(data, "battery.json"),
                      TM_ENV=json.dumps(lingkungan))
    import termuxgui
    termuxgui.jendela = jendela
    if akar not in sys.path:
        sys.path.insert(0, akar)
    import taskmanager
    taskmanager.main()
