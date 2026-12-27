"""Build a private diagnostic copy, changing only AcademicRequests.class."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile

ROOT = "com/example/sms/schedule/AcademicRequests"
JAVA = "backend/src/main/java/" + ROOT + ".java"
CLASS = "BOOT-INF/classes/" + ROOT + ".class"
SOURCE = "f4c19601b429c2b99330e8e9a3853121ed8a1ebd118f4c9146a545440657ef05"
JAR = "b7a113f4f064ee42c18852d8d103df43f36d16818e1cfd8f712c6b717987ca86"


def instrument(code):
    def insert(original, replacement):
        nonlocal code
        assert code.count(original) == 1, original
        code = code.replace(original, replacement)

    marker = "    Map<String,Object> searchApproved("
    insert(marker, r'''    private static final ThreadLocal<long[]> metrics=ThreadLocal.withInitial(()->new long[2]);

    private Proposal readTimed(StoredProposal k) {
        long[] t=metrics.get();
        long start=System.nanoTime();
        try {
            return readProposal(k.course,k.data,true);
        } finally {
            t[0]+=System.nanoTime()-start;
            t[1]++;
        }
    }

    private static void emit(long... items) {
        try {
            var s=new StringBuilder();
            for (long item:items) s.append(item).append(' ');
            java.nio.file.Files.writeString(java.nio.file.Path.of(System.getenv("FOLIO_TIMING_FILE")),
                    s.toString().trim()+"\n",java.nio.file.StandardOpenOption.APPEND);
        } catch (java.io.IOException ex) {
            throw new IllegalStateException(ex);
        }
    }

''' + marker)
    insert("k->readProposal(k.course,k.data,true)", "this::readTimed")
    insert("boolean prefilter=!dayKeys", """metrics.remove();
        long start=System.nanoTime();
        boolean prefilter=!dayKeys""")
    insert("if (prefilter) sql=approvedSql(dayKeys.size(),true);",
           """if (prefilter) sql=approvedSql(dayKeys.size(),true);
        long issued=System.nanoTime();""")
    insert("var version=versionDigest();", """long callback=System.nanoTime(),read=0,detail=0,hash=0,count=0;
            var version=versionDigest();""")
    insert("while (batch.size()<500 && rs.next()) batch.add(approvalRow(rs,columns));",
           """long beforeRead=System.nanoTime();
                while (batch.size()<500 && rs.next()) batch.add(approvalRow(rs,columns));
                read+=System.nanoTime()-beforeRead;
                count+=batch.size();""")
    insert("addWeeklyDetails(batch,viewer,true);", """long beforeDetail=System.nanoTime();
                addWeeklyDetails(batch,viewer,true);
                detail+=System.nanoTime()-beforeDetail;""")
    insert("version.update(json.writeValueAsBytes(hit));",
           """long beforeHash=System.nanoTime();
                        version.update(json.writeValueAsBytes(hit));
                        hash+=System.nanoTime()-beforeHash;""")
    insert('''return Map.of("page",window,"requests",window.page()==page?requested:last,
                    "resultVersion",HexFormat.of().formatHex(version.digest()));''',
           '''long finalizeStart=System.nanoTime();
            String result=HexFormat.of().formatHex(version.digest());
            hash+=System.nanoTime()-finalizeStart;
            long done=System.nanoTime();
            long[] t=metrics.get();
            emit(page,prefilter?1:0,count,total,t[1],issued-start,callback-issued,read,detail,t[0],hash,done-start);
            metrics.remove();
            return Map.of("page",window,"requests",window.page()==page?requested:last,"resultVersion",result);''')
    return code


def make(tmp, source, jar):
    assert sha256(jar.read_bytes()).hexdigest() == JAR
    with ZipFile(source) as z:
        raw = z.read(JAVA)
    assert sha256(raw).hexdigest() == SOURCE
    body = instrument(raw.decode("utf8").replace("\r\n", "\n")).encode("utf8")
    src = tmp / "AcademicRequests.java"
    src.write_bytes(body)
    result = tmp / "diagnostic.jar"
    with ZipFile(jar) as z:
        for name in z.namelist():
            if name.startswith("BOOT-INF/classes/") and name.endswith(".class") or (
                    name.startswith("BOOT-INF/lib/") and name.endswith(".jar")):
                z.extract(name, tmp)
        cp = os.pathsep.join(str(tmp / name) for name in ("BOOT-INF/classes", "BOOT-INF/lib/*"))
        subprocess.run(["javac", "-proc:none", "--release", "17", "-parameters", "-encoding", "UTF-8",
                        "-cp", cp, "-d", str(tmp / "out"), str(src)], check=True)
        probe = (tmp / "out" / (ROOT + ".class")).read_bytes()
        with ZipFile(result, "x") as out:
            for entry in z.infolist():
                out.writestr(entry, probe if entry.filename == CLASS else z.read(entry))
    with ZipFile(jar) as original, ZipFile(result) as annotated:
        assert original.namelist() == annotated.namelist()
        assert [n for n in original.namelist() if original.read(n) != annotated.read(n)] == [CLASS]
    return result, dict(java=sha256(body).hexdigest(), compiled=sha256(probe).hexdigest(),
                        jar=sha256(result.read_bytes()).hexdigest())
