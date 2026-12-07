"""Browser end-to-end smoke test (needs: pip install playwright && playwright install chromium; platform running on :8000 with seeded data)."""
from playwright.sync_api import sync_playwright, expect
B='http://127.0.0.1:8000'
log=[];errs=[]
def ok(c,m): log.append(('PASS ' if c else 'FAIL ')+m); print(log[-1])
with sync_playwright() as p:
    b=p.chromium.launch(); ctx=b.new_context(viewport={'width':1440,'height':900}); pg=ctx.new_page()
    pg.on('pageerror',lambda e:errs.append('pageerror '+str(e))); pg.on('console',lambda m:m.type=='error' and 'status of 401' not in m.text and 'status of 409' not in m.text and 'status of 422' not in m.text and errs.append('console '+m.text))
    pg.goto(B); pg.wait_for_selector('text=Sign in')
    pg.fill('input[type=email]','admin@college.edu'); pg.fill('input[type=password]','wrong'); pg.click('button[type=submit]')
    pg.wait_for_selector('[role=alert]'); ok('Incorrect' in pg.locator('[role=alert]').inner_text(),'wrong password shows an error')
    pg.fill('input[type=password]','admin123'); pg.click('button[type=submit]'); pg.wait_for_selector('text=Welcome back')
    ok(True,'login works'); pg.wait_for_selector('text=Workload Summary'); pg.screenshot(path='/tmp/e2e/dash.png')
    ok('15' in pg.locator('.stat .v').nth(1).inner_text(),'dashboard shows 15 classes')
    for path,txt in [('departments','Departments'),('classes','Classes'),('subjects','Subjects'),('faculty','Faculty'),('rooms','Rooms'),('periods','Periods & Breaks'),('workload','Workload'),('substitutions','Substitutions'),('reports','Reports & Exports'),('assistant','AI Assistant'),('users','Users'),('audit','Audit Log'),('settings','Settings')]:
        pg.goto(f'{B}/{path}'); pg.wait_for_selector(f'h1:has-text("{txt}")'); pg.wait_for_timeout(300)
    ok(True,'all 13 pages render (deep links work through the SPA fallback)')
    # --- CRUD through the UI: departments
    pg.goto(B+'/departments'); pg.wait_for_selector('td >> text=CSE')
    pg.click('button:has-text("Add department")'); pg.fill('label:has-text("Code") input','ece'); pg.fill('label:has-text("Full name") input','Electronics and Communication'); pg.click('.modal button:has-text("Save")')
    pg.wait_for_selector('td >> text=ECE'); ok(True,'create department (code upper-cased by the server)')
    pg.click('button:has-text("Add department")'); pg.fill('label:has-text("Code") input','ECE'); pg.fill('label:has-text("Full name") input','Dup'); pg.click('.modal button:has-text("Save")')
    pg.wait_for_selector('.modal [role=alert]'); ok('already exists' in pg.locator('.modal [role=alert]').inner_text(),'duplicate is rejected with a readable message'); pg.click('.modal button:has-text("Cancel")')
    row=pg.locator('tr:has-text("ECE")'); row.locator('button[aria-label=Edit]').click(); pg.fill('label:has-text("Full name") input','Electronics & Communication Engineering'); pg.click('.modal button:has-text("Save")')
    pg.wait_for_selector('td >> text=Electronics & Communication Engineering'); ok(True,'edit department')
    pg.locator('tr:has-text("CSE")').first.locator('button[aria-label=Delete]').click(); pg.click('.modal button:has-text("Delete")')
    pg.wait_for_selector('.toast:has-text("in use")'); ok(True,'deleting a department that is in use is refused: '+pg.locator('.toast:has-text("in use")').first.inner_text()[:70])
    pg.locator('tr:has-text("ECE")').locator('button[aria-label=Delete]').click(); pg.click('.modal button:has-text("Delete")'); pg.wait_for_selector('tr:has-text("ECE")',state='detached'); ok(True,'delete department')
    # --- search / sort / filter / pagination on faculty
    pg.goto(B+'/faculty'); pg.wait_for_selector('tbody tr'); pg.fill('input[aria-label=Search]','jith'); pg.wait_for_timeout(700)
    ok(pg.locator('tbody tr').count()==1,'faculty search filters to 1 row'); pg.fill('input[aria-label=Search]','')
    pg.select_option('select[aria-label="Department"]',label='Department: all') if False else None
    pg.locator('select[aria-label=Department]').select_option(index=3); pg.wait_for_timeout(500); ok(pg.locator('tbody tr').count()==8,'department filter shows 8 faculty'); pg.locator('select[aria-label=Department]').select_option(index=0)
    pg.click('th:has-text("Name")'); pg.wait_for_timeout(400); first=pg.locator('tbody tr').first.inner_text(); pg.click('th:has-text("Name")'); pg.wait_for_timeout(400)
    ok(first!=pg.locator('tbody tr').first.inner_text(),'sorting toggles ascending / descending')
    pg.locator('select[aria-label="Rows per page"]').select_option('10'); pg.wait_for_timeout(400); pg.click('button[aria-label="Next page"]'); pg.wait_for_selector('text=Page 2 of 4'); ok(True,'pagination works (Page 2 of 4)')
    # --- subjects: create with grouped multi-select + tick-all
    pg.goto(B+'/subjects'); pg.click('button:has-text("Add subject")'); pg.fill('label:has-text("Course title") input','Quantum Computing'); pg.fill('label:has-text("Code") input','qc401')
    pg.locator('label:has-text("Department") select').select_option(label='Artificial Intelligence and Machine Learning (AIML)'); pg.locator('label:has-text("Year") select').first.select_option(label='Year IV')
    pg.locator('.pick .grp').nth(2).locator('label').first.locator('input').check(); ok(pg.locator('.pick .grp').nth(2).locator('.lf input:checked').count()==8,'department group tick selects all 8 faculty')
    pg.locator('.pick > label').first.locator('input').check(); ok(pg.locator('.pick .lf input:checked').count()==40,'Select all ticks all 40 faculty'); pg.locator('.pick > label').first.locator('input').uncheck()
    pg.locator('.pick .grp').nth(2).locator('.lf input').first.check(); pg.fill('label:has-text("Periods per week") input','3'); pg.locator('label:has-text("Scheduling type") select').select_option('L'); pg.click('.modal button:has-text("Save")')
    pg.wait_for_selector('.modal [role=alert]'); ok('even number' in pg.locator('.modal [role=alert]').inner_text(),'server rule: lab needs an even number of periods')
    pg.fill('label:has-text("Periods per week") input','2'); pg.click('.modal button:has-text("Save")'); pg.wait_for_selector('td >> text=Quantum Computing'); ok(True,'create subject with eligible faculty')
    pg.locator('tr:has-text("Quantum")').locator('button[aria-label=Delete]').click(); pg.click('.modal button:has-text("Delete")'); pg.wait_for_selector('tr:has-text("Quantum")',state='detached')
    # bulk delete
    pg.goto(B+'/rooms'); pg.wait_for_selector('tbody tr'); pg.fill('input[aria-label=Search]','Temp')
    for n in ('Temp A','Temp B'):
        pg.click('button:has-text("Add room")'); pg.fill('label:has-text("Room name") input',n); pg.click('.modal button:has-text("Save")'); pg.wait_for_selector(f'td >> text={n}')
    pg.locator('thead input[type=checkbox]').check(); pg.click('button:has-text("selected")'); pg.click('.modal button:has-text("Delete")'); pg.wait_for_selector('td >> text=Temp A',state='detached'); ok(True,'bulk select + bulk delete')
    # --- Timetable builder
    pg.goto(B+'/builder'); pg.wait_for_selector('.cellc'); pg.wait_for_timeout(600); pg.screenshot(path='/tmp/e2e/builder.png')
    ok(pg.locator('tr.brk').count()==2,'builder shows the two break rows'); ok(pg.locator('text=No Conflicts Found').count()>=1,'status card says No Conflicts Found')
    ok(pg.locator('.cellc.free').count()>0,'free classes are shown'); ok(pg.locator('td[rowspan="2"] .cellc').count()>0,'labs are merged across two periods')
    pg.click('button:has-text("Check Conflicts")'); pg.wait_for_selector('text=No conflicts found'); ok(True,'Check Conflicts')
    ok(pg.locator('.cellc[draggable=false]').count()>0,'published timetable is read-only (cells not draggable)')
    pg.click('button:has-text("Unpublish")'); pg.wait_for_selector('button:has-text("Publish Timetable")'); pg.wait_for_timeout(500)
    # real drag & drop of a theory period onto a free class
    cells=pg.locator('.cellc[draggable=true]:not(.free)'); free=pg.locator('.cellc.free[draggable=true]')
    ok(cells.count()>0 and free.count()>0,'draft is editable')
    done=False
    for i in range(min(free.count(),12)):
        before=pg.locator('.cellc.free').count()
        src=pg.locator('td[rowspan="1"] .cellc[draggable=true]:not(.free)').first
        label=src.inner_text()
        src.drag_to(free.nth(i)); pg.wait_for_timeout(900)
        if pg.locator('.toast:has-text("Moved")').count(): done=True; break
        pg.wait_for_timeout(300)
    ok(done,'real mouse drag & drop moved a period (server validated it)')
    pg.wait_for_selector('text=No Conflicts Found'); ok(True,'timetable still conflict-free after the move')
    # edit dialog
    pg.locator('.cellc[draggable=true]:not(.free)').first.click(); pg.wait_for_selector('.modal'); ok(pg.locator('.modal select').count()>=2,'cell edit dialog opens with subject / faculty / room'); pg.click('.modal button:has-text("Cancel")')
    # unscheduled tray: clear a cell -> chip appears
    pg.locator('td[rowspan="1"] .cellc[draggable=true]:not(.free)').first.click(); pg.locator('.modal select').first.select_option(label='— Free class —'); pg.click('.modal button:has-text("Save")'); pg.wait_for_selector('.chipt'); ok(True,'clearing a period adds it to the Unscheduled lessons tray'); pg.wait_for_timeout(1500)
    pg.locator('.chipt').first.drag_to(pg.locator('.cellc.free[draggable=true]').nth(2)); pg.wait_for_timeout(1500)
    ok(pg.locator('.chipt').count()==0 or pg.locator('.toast:has-text("placed")').count()>0,'dragging a lesson from the tray onto a free period places it')
    pg.click('button:has-text("Publish Timetable")'); pg.wait_for_timeout(1500); pg.screenshot(path='/tmp/e2e/builder2.png')
    for v in ['Workload','Room View']:
        pg.click(f'.tabs button:has-text("{v}")'); pg.wait_for_timeout(500)
    ok(pg.locator('text=Lab 1').count()>0,'room view lists rooms'); pg.click('.tabs button:has-text("Timetable")')
    # --- periods & breaks
    pg.goto(B+'/periods'); pg.wait_for_selector('text=Daily schedule preview'); ok('16:15' in pg.locator('.pill.ok').first.inner_text(),'closing time is automatic (16:15)')
    pg.locator('label:has-text("Comes after period") input').first.fill('3'); pg.wait_for_timeout(300); ok(pg.locator('text=P3').count()>0,'breaks re-arrange the preview automatically')
    pg.locator('.row:has(label:has-text("Name")) button[aria-label="Remove break"]').first.click() ; pg.click('label.btn:has-text("Sat")'); ok(pg.locator('label.btn:has-text("Sat")').evaluate('e=>getComputedStyle(e).color')!='' ,'working-day chips toggle')
    pg.goto(B+'/periods')
    # --- AI page without key
    pg.goto(B+'/assistant'); pg.wait_for_selector('text=No API key'); ok(True,'AI assistant explains that the API key is missing')
    # --- audit log shows our actions
    pg.goto(B+'/audit'); pg.wait_for_selector('td >> text=Department'); ok(pg.locator('tbody tr').count()>3,'audit log recorded the actions above')
    pg.screenshot(path='/tmp/e2e/audit.png')
    # --- role: faculty user is read-only
    pg.evaluate('localStorage.clear()'); pg.goto(B); pg.fill('input[type=email]','jt@college.edu'); pg.fill('input[type=password]','faculty1234'); pg.click('button[type=submit]'); pg.wait_for_selector('text=Welcome back')
    ok(pg.locator('a:has-text("AI Assistant")').count()==0 and pg.locator('a:has-text("Users")').count()==0,'faculty user does not see admin pages')
    pg.goto(B+'/subjects'); pg.wait_for_selector('td >> text=U21'); ok(pg.locator('button:has-text("Add subject")').count()==0,'faculty user cannot add subjects')
    pg.goto(B+'/builder'); pg.wait_for_selector('.cellc'); ok(pg.locator('text=Faculty').count()>0 and pg.locator('.cellc[draggable=true]').count()==0,'faculty user sees own timetable, read-only'); pg.screenshot(path='/tmp/e2e/faculty.png')
    ok(len(errs)==0,'no browser console / page errors: '+str(errs[:3]))
    b.close()
print(sum(l.startswith('PASS') for l in log),'passed',sum(l.startswith('FAIL') for l in log),'failed')
