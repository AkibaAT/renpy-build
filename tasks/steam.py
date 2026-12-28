from renpybuild.context import Context
from renpybuild.task import task
import zipfile

sdk = "steamworks_sdk_165.zip"


@task(kind="host", platforms="all", always=True)
def unpack_sdk(c: Context):
    archive = c.path("{{ tars }}/" + sdk)
    steam_dir = c.path("{{ install }}/steam")

    if not archive.is_file():
        c.rmtree("{{ install }}/steam")
        c.rmtree("{{ pytmp }}/steam")
        c.unlink("{{ renpy }}/steamapi.py")
        return

    st = archive.stat()
    stamp = f"{archive}:{st.st_mtime_ns}:{st.st_size}"
    marker = steam_dir / ".archive"
    if marker.is_file() and marker.read_text() == stamp:
        return

    c.clean("{{ install }}/steam")
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(steam_dir)
    marker.write_text(stamp)


@task(kind="arch", platforms="linux,windows,mac", always=True)
def build(c: Context):
    if c.platform == "linux" and c.arch == "x86_64":
        c.var("steamdll", "{{ host }}/steam/sdk/redistributable_bin/linux64/libsteam_api.so")
    elif c.platform == "linux" and c.arch == "aarch64":
        c.var("steamdll", "{{ host }}/steam/sdk/redistributable_bin/linuxarm64/libsteam_api.so")
    elif c.platform == "windows" and c.arch == "x86_64":
        c.var("steamdll", "{{ host }}/steam/sdk/redistributable_bin/win64/steam_api64.dll")
    elif c.platform == "mac":
        c.var("steamdll", "{{ host }}/steam/sdk/redistributable_bin/osx/libsteam_api.dylib")
    else:
        return

    if not c.path("{{ host }}/steam/sdk").exists():
        c.unlink("{{ dlpa }}/" + c.path("{{ steamdll }}").name)
        return

    c.run("install -d {{ dlpa }}")
    c.run("cp {{steamdll}} {{dlpa}}")

    c.run("install -d {{pytmp}}/steam")
    c.run(
        "python3 {{ root }}/steamapi/generate.py {{ host }}/steam/sdk/public/steam/steam_api.json {{ pytmp }}/steam/steamapi.py"
    )

    c.run("cp {{ pytmp }}/steam/steamapi.py {{renpy}}/steamapi.py")
