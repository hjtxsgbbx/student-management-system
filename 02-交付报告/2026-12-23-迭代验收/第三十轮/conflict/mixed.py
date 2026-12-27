"""Turn a 51-student fixture into 101. Delay page 2 until another login has written v8."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback
from urllib.parse import parse_qs, urlsplit

sys.dont_write_bytecode = True
import collect as c

HERE = Path(__file__).resolve().parent
c.IDS.extend(f"extra{i}" for i in range(57,107))
SEED = (c.EXTRA.replace("SYSTEM_RANGE(10,56)", "SYSTEM_RANGE(10,106)")
        .replace("CONCAT('20990000',x)", "CONCAT('2099000',LPAD(CAST(x AS VARCHAR),3,'0'))")
        .replace("student_id='extra56'", "student_id='extra106'"))


def run(base,browser):
    port=c.loopback_port(base)
    status,body,_=c.send(port,"POST","/api/auth/login",body=dict(loginName=c.TEACHER[0],password=c.TEACHER[1]))
    assert status==200
    token=body["token"]
    events=[]
    page=browser.new_page(viewport={"width":1280,"height":920})
    data=dict(initial=c.open_sheet(page,base))
    def save(version,idx,score):
        payload=dict(version=version,scores=[dict(studentId=c.IDS[idx],score=score)])
        status,response,_=c.send(port,"PUT",c.URL,token,payload)
        assert status==200 and response["version"]==version+1 and response["savedDraftCount"]==1
        events.append(["peer",version,version+1,idx+1,score])

    c.field(page,0).fill("79.5")
    save(6,1,97)
    data["conflict"]=c.put(page,"ws-save")
    writes=[]
    page.on("request",lambda r: writes.append(r.method) if c.URL in r.url and r.method!="GET" else None)
    counter=0
    def coordinate(route):
        nonlocal counter
        query=parse_qs(urlsplit(route.request.url).query)
        number=int(query["page"][0])
        assert route.request.method=="GET" and query["pageSize"]==["100"]
        counter+=1
        if counter==2:
            assert number==2
            save(7,100,87.5)
        response=route.fetch()
        obj=response.json()
        ids=[row["studentId"] for row in obj["scores"]]
        assert ids==c.IDS[(number-1)*100:number*100]
        events.append(["preview",response.status,number,obj["version"],obj["total"],len(ids),
                       obj["scores"][1 if number==1 else 0]["score"]])
        route.fulfill(response=response)

    page.route("**"+c.URL+"?*",coordinate)
    refresh=page.locator("#refresh-scores")
    refresh.press("Enter")
    message=page.locator("#refresh-status")
    c.expect(message).to_contain_text("未能读取同一版本")
    c.expect(page.locator("#class-snapshot")).to_be_hidden()
    c.expect(c.field(page,0)).to_have_value("79.5")
    data["interrupted"]=dict(status=message.inner_text(),reads=counter,
                             visible=page.locator("#class-snapshot").is_visible(),draft=c.field(page,0).input_value())
    refresh.press("Enter")
    c.expect(page.locator("#class-version")).to_contain_text("v8")
    pages=[]
    for n in (1,2,3):
        if n>1:
            page.locator("#snapshot-next").press("Enter")
        c.expect(page.locator("#snapshot-page")).to_contain_text(f"第 {n} / 3 页")
        rows=page.locator("#class-snapshot tbody tr")
        pages.append(rows.count())
    last=rows.first.locator("td").all_text_contents()[-2:]
    page.locator("#snapshot-changes").click()
    c.expect(rows).to_have_count(1)
    data.update(events=events,reads=counter,writes=writes,pages=pages,last=last,
                changes=rows.first.locator("td").all_text_contents()[-2:],draft=c.field(page,0).input_value())
    for number in (1,2):
        code,verify,_=c.send(port,"GET",f"{c.URL}?page={number}&pageSize=100",token)
        assert code==200 and verify["version"]==8 and verify["total"]==101
        data[f"saved{number}"]=[s["score"] for s in verify["scores"]]
    return data


def main(jar,output):
    assert c.digest(jar)==c.JAR and not output.exists()
    c.server.assert_runtime_fixture_free(jar)
    with TemporaryDirectory() as temp:
        addition=Path(temp)/"extra.sql"
        addition.write_text(SEED,encoding="utf8")
        args=[s+","+addition.as_uri() if s.startswith("--spring.sql.init.data-locations=") else s
              for s in c.server.fixture_args()]
        with c.server.test_server(*args,jar=jar,env=c.server.server_env(c.os.environ, True)) as base, c.sync_playwright() as p:
            browser=p.chromium.launch(channel="msedge")
            data=run(base,browser)
            data.update(browser=browser.version,utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            browser.close()
    data.update(jar=c.digest(jar),fixture=c.digest(c.server.FIXTURE),script=c.digest(Path(__file__)),
                helper=c.digest(HERE/"collect.py"))
    with output.open("x",encoding="utf8") as f:
        json.dump(data,f,ensure_ascii=False,indent=2)


if __name__=="__main__":
    if not __debug__ or len(sys.argv)!=3:
        raise SystemExit("Use python -B -X utf8 mixed.py JAR NEW_RESULT_FILE")
    try:
        main(*(Path(s).resolve() for s in sys.argv[1:]))
    except Exception as error:
        frames=[f"{f.name}@{f.lineno}" for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).parent.resolve()==HERE]
        raise SystemExit(f"{type(error).__name__}: {' / '.join(frames)}") from None
    print("Capture complete")
