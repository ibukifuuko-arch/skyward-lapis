#!/usr/bin/env python3
"""把设备 vendor 分区里的 AIDL 声明抄出来，合成一份 recovery 能读的 fragment。

servicemanager 是 recovery 专用构建（VintfObjectRecovery::getRecoveryHalManifest），
只读 /system/etc/vintf/ 下的 fragment；/vendor 下的明明挂上了也不读。
所以打包时把 vendor 的声明复制进 ramdisk，它第一次启动就看得见。
"""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = "/tmp/vintf"
SKIP = {
    # 上游自己就带这两份，重复声明会被 libvintf 当成冲突
    ("android.hardware.fastboot", "IFastboot/default"),
    ("android.hardware.health", "IHealth/default"),
    ("android.hardware.boot", "IBootControl/default"),
}


def sh(cmd, **kw):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, **kw)


def main():
    os.makedirs(OUT, exist_ok=True)
    r = sh("cd %s && python3 pc.py 'adb shell ls /vendor/etc/vintf/manifest/'" % HERE)
    names = [n.strip() for n in r.stdout.split() if n.strip().endswith(".xml")]
    if not names:
        print("no manifests:", r.stdout, r.stderr, file=sys.stderr)
        return 1
    hal = []
    seen = set()
    for name in names:
        local = os.path.join(OUT, name)
        r = sh("cd %s && python3 pc.py 'adb shell cat /vendor/etc/vintf/manifest/%s' > %s" % (HERE, name, local))
        raw = open(local, encoding="utf-8", errors="replace").read()
        end = raw.rfind("</manifest>")
        if end < 0:
            print("skip", name, "no manifest element", file=sys.stderr)
            continue
        raw = raw[: end + len("</manifest>")]
        try:
            root = ET.fromstring(raw)
        except Exception as e:
            print("skip", name, e, file=sys.stderr)
            continue
        for h in root.findall("hal"):
            if h.get("format") != "aidl":
                continue
            pkg = (h.findtext("name") or "").strip()
            ver = (h.findtext("version") or "").strip()
            fq = []
            f = h.findtext("fqname")
            if f:
                fq.append(f.strip())
            for i in h.findall("interface"):
                inm = (i.findtext("name") or "").strip()
                for inst in i.findall("instance"):
                    fq.append("%s/%s" % (inm, (inst.text or "").strip()))
            for one in fq:
                key = (pkg, one)
                if key in seen or key in SKIP:
                    continue
                seen.add(key)
                hal.append((pkg, ver or "1", one))

    # 一个 package+version 只能有一个 <hal>：libvintf 把重复的整块当冲突
    grouped = {}
    for pkg, ver, one in hal:
        grouped.setdefault((pkg, ver), []).append(one)
    lines = ['<manifest version="1.0" type="framework">']
    for (pkg, ver), ones in sorted(grouped.items()):
        lines.append('    <hal format="aidl">')
        lines.append('        <name>%s</name>' % pkg)
        lines.append('        <version>%s</version>' % ver)
        for one in sorted(ones):
            lines.append('        <fqname>%s</fqname>' % one)
        lines.append('    </hal>')
    lines.append('</manifest>')
    to = os.path.join(OUT, "vendor-services.xml")
    open(to, "w").write("\n".join(lines) + "\n")
    print("wrote %s with %d declarations (from %d files)" % (to, len(hal), len(names)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
