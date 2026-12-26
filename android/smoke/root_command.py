"""Prints the shell command that the app hands to su, made by the app's own code.   root_command.py DATA_DIR LIB_DIR HOME"""
import json, os, shlex, sys
data, lib, rumah = sys.argv[1:]
sini = os.path.dirname(os.path.abspath(__file__))
os.environ.update(TM_HOST="Task Manager", TM_HOME=rumah, TM_ENV=json.dumps(
    {"PYTHONHOME": data + "/py", "PYTHONUTF8": "1", "LD_LIBRARY_PATH": lib}))
sys.path[:0] = [os.path.join(sini, "../../termux/bin/taskmanager"), os.path.join(sini, "../app/src/main/python")]
import taskmanager
sh = taskmanager.perintah_root([lib + "/libtmpython.so", data + "/tm_data.py", "--layani"])
print(shlex.split(sh[2])[3])                              # exec su -c <command>
