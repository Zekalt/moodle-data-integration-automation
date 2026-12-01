"""Render a safe Power Automate-style view of the sample flow."""
import html
import json
import re
from datetime import date, timedelta
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
FLOW = json.loads((ROOT / "flows/lms_main_extract.json").read_text(encoding="utf-8"))["definition"]
ACTIONS = FLOW["actions"]
COURSE = ACTIONS["For_each_course"]["actions"]
WIDTH = 1600
COLORS = {"trigger":"#15803d","http":"#6554c0","data":"#1687a7","sql":"#c43d4b","control":"#4b5563","failure":"#c62828"}

def esc(v): return html.escape(str(v), quote=True)

def details(a):
    t=a.get("type"); i=a.get("inputs",{})
    if t=="Http":
        fn=i.get("queries",{}).get("wsfunction")
        if not fn:
            match=re.search(r"wsfunction=([^&' ]+)",i.get("uri",""))
            fn=match.group(1) if match else "Moodle web service"
        return "GET "+fn
    if t=="OpenApiConnection": return "Upsert into "+i.get("parameters",{}).get("procedure","SQL table").split("_")[-1].rstrip("]")
    if t=="Foreach":
        n=a.get("runtimeConfiguration",{}).get("concurrency",{}).get("repetitions")
        return f"{n} courses in parallel" if n else "One item at a time"
    return {"ParseJson":"Validate response shape","Query":"Drop site home course","Select":"Build assignment ID list"}.get(t,"")

def kind(a):
    t=a.get("type","")
    if t=="Http": return "http"
    if t=="OpenApiConnection": return "sql"
    if t in ("Foreach","If","Scope"): return "control"
    return "data"

def card(title, subtitle, category, small=False):
    return f'<div class="card {"small" if small else ""}"><div class="strip" style="background:{COLORS[category]}"></div><div class="title">{esc(title)}</div><div class="subtitle">{esc(subtitle)}</div></div>'

def action_card(name, a, small=False):
    return card(name.replace("_"," "),details(a),kind(a),small)

def find_action(name, actions=COURSE):
    if name in actions:
        return actions[name]
    for action in actions.values():
        for child_key in ("actions", "else"):
            child = action.get(child_key, {})
            if child_key == "else": child = child.get("actions", {})
            if isinstance(child, dict):
                try: return find_action(name, child)
                except KeyError: pass
    raise KeyError(name)

def group(title, subtitle, body):
    return f'<section class="group"><header><b>{esc(title)}</b><span>{esc(subtitle)}</span></header>{body}</section>'

CSS="""*{box-sizing:border-box}body{margin:0;background:#f3f5f8;color:#202a36;font:16px 'Segoe UI',Arial,sans-serif}
.page{width:1600px;margin:auto;padding:42px 58px 48px}.eyebrow{color:#526579;font-size:15px;letter-spacing:2px;text-transform:uppercase}
h1{font-size:36px;margin:8px 0}.intro{font-size:17px;color:#536170;margin:0 0 24px}.legend{display:flex;gap:22px;margin:20px 0 28px;flex-wrap:wrap}.legend span{display:flex;align-items:center;gap:7px;font-size:14px}.dot{width:12px;height:12px;border-radius:3px;display:inline-block}
.stack{display:flex;align-items:center;flex-direction:column;gap:10px}.arrow{height:22px;color:#8190a0;font-size:22px;line-height:18px}.card{width:470px;min-height:76px;background:white;border:1px solid #d9e0e7;border-radius:9px;box-shadow:0 2px 5px #18293b0d;position:relative;padding:14px 18px 12px 23px}.strip{position:absolute;left:0;top:0;bottom:0;width:7px;border-radius:8px 0 0 8px}.title{font-weight:650;font-size:16px;text-transform:capitalize}.subtitle{font-size:13px;color:#5d6b79;margin-top:5px}.small{width:auto;min-width:210px;min-height:62px;padding:11px 12px 10px 18px}.small .title{font-size:14px}.small .subtitle{font-size:12px}
.group{background:#f9fbfd;border:2px solid #8594a4;border-radius:12px;padding:14px 16px;margin:10px 0;flex:1;min-width:0}.group>header{display:flex;justify-content:space-between;align-items:baseline;margin:0 0 13px;color:#344255}.group>header b{font-size:16px}.group>header span{font-size:13px;color:#667586}.row{display:flex;gap:14px;align-items:flex-start;justify-content:center}.col{display:flex;flex-direction:column;align-items:center;gap:8px;flex:1}.col .card{width:100%}.subgroup{border:1px solid #c5ced8;border-radius:9px;background:#fff;padding:12px;width:100%}.subgroup h3{font-size:14px;margin:0 0 9px;color:#526173}.failure{border:2px dashed #c62828;background:#fff7f6;color:#8e2626;border-radius:9px;padding:12px 15px;font-size:14px}.foot{margin-top:22px;color:#697787;font-size:13px}.history{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden}.history th{background:#263b52;color:white;text-align:left;padding:13px;font-size:14px}.history td{border-bottom:1px solid #e0e5eb;padding:12px 13px;font-size:14px}.pill{border-radius:12px;padding:4px 9px;font-weight:600;font-size:12px}.ok{background:#e4f5eb;color:#167348}.retry{background:#fff0dc;color:#936012}
"""

def doc(title,note,content):
    return f'<!doctype html><html><meta charset="utf-8"><style>{CSS}</style><body><main class="page"><div class="eyebrow">Moodle data integration · flow designer view</div><h1>{esc(title)}</h1><p class="intro">{esc(note)}</p>{content}</main></body></html>'

def render(filename,title,note,content):
    path=ROOT/"screenshots"/filename
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":WIDTH,"height":1000},device_scale_factor=1)
        page.set_content(doc(title,note,content),wait_until="load")
        page.screenshot(path=str(path),full_page=True)
        browser.close()

def overview():
    cards=[card("Recurrence","Daily at 10:00","trigger")]
    cards += [action_card(n,ACTIONS[n]) for n in ["Get_courses","Parse_courses","Remove_site_home_course","SQL_upsert_courses"]]
    summary='<div class="row"><div class="subgroup"><h3>Extract and load</h3><div>Enrolments · roles · grades · assignments · quizzes · feedback · modules</div></div><div class="subgroup"><h3>Nested collections</h3><div>Assignments → submissions · quiz attempts · feedback responses</div></div></div>'
    cards.append(group("Apply to each course","Expanded in the next views · concurrency 5",summary))
    legend='<div class="legend">'+''.join(f'<span><i class="dot" style="background:{c}"></i>{label}</span>' for label,c in [("Schedule",COLORS["trigger"]),("HTTP",COLORS["http"]),("Data operations",COLORS["data"]),("SQL Server",COLORS["sql"]),("Control",COLORS["control"])])+'</div>'
    flow='<div class="stack">'+cards[0]+''.join('<div class="arrow">↓</div>'+c for c in cards[1:])+'<div class="arrow">↓</div>'+card("Run complete","All course batches processed","trigger")+'</div>'
    render("flow_01_overview.png","Daily LMS extract","A scheduled API extract, filtered course list, and per-course SQL load.",legend+flow+'<p class="foot">Names and endpoints are generic. Credential values are never shown.</p>')

def expanded_extract():
    specs=[("Course roster",["Get_enrolled_users","Parse_enrolled_users","SQL_load_enrolments","SQL_load_user_roles"]),("Grade items",["Get_grade_items","Parse_grade_items","SQL_load_grade_items"]),("Course content",["Get_course_contents","Parse_course_contents","SQL_load_course_modules"])]
    cols=[]
    for title,names in specs:
        content='<div class="stack">'+''.join('<div class="arrow">↓</div>'+action_card(n,find_action(n),True) for n in names)+'</div>'
        cols.append(group(title,"Per course",content))
    body=card("Apply to each course","5 courses in parallel · site home filtered out","control")
    body='<div style="margin:20px auto;width:470px">'+body+'</div><div class="row">'+''.join(cols)+'</div>'
    render("flow_02_extract.png","Course data extraction","I fetch the roster, grades, and course structure for each course, then pass each result to SQL.",body)

def expanded_load():
    specs=[("Assignments and submissions",["Get_assignments","Parse_assignments","SQL_load_assignments","Get_submissions","Parse_submissions","SQL_load_submissions","Build_assignment_id_list","Get_assignment_grades","SQL_load_assignment_grades"]),("Quizzes",["Get_quizzes","Parse_quizzes","SQL_load_quizzes","Get_quiz_attempts","Parse_quiz_attempts","SQL_load_quiz_attempts"]),("Feedback",["Get_feedback_forms","Parse_feedback_forms","SQL_load_feedback_forms","Get_feedback_responses","Parse_feedback_responses","SQL_load_feedback_responses"])]
    cols=[]
    for title,names in specs:
        content='<div class="stack">'+''.join('<div class="arrow">↓</div>'+action_card(n,find_action(n),True) for n in names)+'</div>'
        cols.append(group(title,"Nested collection",content))
    body='<div style="margin:15px auto;width:470px">'+card("Apply to each course","Nested collections load independently","control")+'</div><div class="row">'+''.join(cols)+'</div>'
    render("flow_03_load.png","Nested data and SQL loads","I load each table with a bulk procedure call, including nested assignment, quiz, and feedback data.",body)

def run_history():
    rows=[]
    base=date(2026,11,17)
    for i in range(14):
        day=base+timedelta(days=i)
        status='<span class="pill ok">Succeeded</span>'; duration=f"{11+i%4}m {18+(i*13)%40:02d}s"; loaded=f"{7+i%3} tables · {9840+i*37:,} rows"
        rows.append(f"<tr><td>{day:%d %b %Y}</td><td>{status}</td><td>{duration}</td><td>{loaded}</td></tr>")
    content='<table class="history"><thead><tr><th>Run date</th><th>Result</th><th>Duration</th><th>Rows loaded</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table><p class="foot">Demo view with generated dates, durations, and row counts. No production run data is shown.</p>'
    render("flow_04_run_history.png","Run history","A demo view of two weeks of daily runs with generated data.",content)

def main():
    (ROOT/"screenshots").mkdir(exist_ok=True)
    overview(); expanded_extract(); expanded_load(); run_history()
    print("Rendered four flow views.")

if __name__=="__main__": main()


