"""Browser test: sign-up / sign-in and strict separation between workspaces (needs the platform running on :8000)."""
from playwright.sync_api import sync_playwright
B = 'http://127.0.0.1:8000'
log, errs = [], []
def ok(c, m): log.append(('PASS ' if c else 'FAIL ') + m); print(log[-1])

def signup(pg, org, name, email, pw='password123'):
    pg.goto(B); pg.wait_for_selector('[role=tab]'); pg.click('[role=tab]:has-text("Create account")')
    pg.fill('label:has-text("College") input', org); pg.fill('label:has-text("Your name") input', name); pg.fill('label:has-text("E-mail") input', email)
    pg.fill('label:has-text("Password (at least") input', pw); pg.fill('label:has-text("Confirm password") input', pw); pg.click('button[type=submit]')
    pg.wait_for_selector('text=Welcome back')

with sync_playwright() as p:
    b = p.chromium.launch()
    def ctx():
        c = b.new_context(viewport={'width': 1440, 'height': 900}); pg = c.new_page()
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: m.type == 'error' and not any(s in m.text for s in ('status of 401', 'status of 409', 'status of 404', 'status of 422')) and errs.append(m.text))
        return pg
    a, bb = ctx(), ctx()
    # --- Alpha signs up: private, empty workspace even though a demo workspace with data exists
    signup(a, 'Alpha College', 'Alice Admin', 'alice@alpha.edu')
    ok(a.locator('.side .pill', has_text='Alpha College').count() == 1, 'sidebar shows the workspace name')
    a.wait_for_selector('text=your workspace is empty'); ok(True, 'new account starts with an EMPTY workspace (the demo college data is not visible)')
    ok(all(v == '0' for v in a.locator('.stat .v').all_inner_texts()), 'all counters are zero')
    a.click('button:has-text("Load sample college")'); a.wait_for_selector('text=Sample college loaded'); a.wait_for_timeout(800)
    ok(a.locator('.stat .v').nth(1).inner_text() == '15', 'sample college loaded into Alpha only (15 classes)')
    a.goto(B + '/builder'); a.wait_for_selector('text=No timetable yet'); a.click('.top button:has-text("New timetable")'); a.wait_for_selector('.modal')
    a.fill('.modal input >> nth=0', 'Alpha timetable'); a.click('.modal button:has-text("Generate with solver")'); a.wait_for_selector('.cellc', timeout=180000)
    ok(a.locator('tr.brk').count() == 2 and a.locator('text=No Conflicts Found').count() >= 1, 'Alpha generated a conflict-free timetable with the solver')
    # --- Beta signs up in a separate browser: sees nothing of Alpha
    signup(bb, 'Beta Institute', 'Bob Admin', 'bob@beta.edu')
    ok(all(v == '0' for v in bb.locator('.stat .v').all_inner_texts()), "Beta's dashboard is empty - Alpha's 15 classes are invisible")
    for path in ('classes', 'subjects', 'faculty', 'rooms'):
        bb.goto(f'{B}/{path}'); bb.wait_for_selector('.empty h3:has-text("records yet")')
    ok(True, 'Beta sees no classes / subjects / faculty / rooms')
    bb.goto(B + '/builder'); bb.wait_for_selector('text=No timetable yet'); ok(True, "Beta sees no timetable (Alpha's is hidden)")
    # same department code in both workspaces is allowed
    bb.goto(B + '/departments'); bb.click('button:has-text("Add department")'); bb.fill('label:has-text("Code") input', 'CSE'); bb.fill('label:has-text("Full name") input', 'Beta Computer Science'); bb.click('.modal button:has-text("Save")')
    bb.wait_for_selector('td >> text=Beta Computer Science'); ok(True, "Beta can create its own 'CSE' department (Alpha already has one)")
    # raw API attempts from Beta's browser against Alpha's ids
    res = bb.evaluate('''async () => { const t = localStorage.getItem('tt_token'); const H = {Authorization: 'Bearer ' + t};
        const mine = await (await fetch('/api/academic/departments', {headers: H})).json();
        const out = []; for (const id of [1,2,3,4,5,6,7,8,9,10]) { const r = await fetch('/api/academic/departments/' + id, {headers: H}); const j = r.ok ? await r.json() : null; out.push(j && j.name !== 'Beta Computer Science' ? 'LEAK' : 'ok'); }
        const tt = await fetch('/api/schedule/timetables/1', {headers: H}); return {mine: mine.total, leaks: out.filter(x => x === 'LEAK').length, tt: tt.status}; }''')
    ok(res['mine'] == 1 and res['leaks'] == 0 and res['tt'] == 404, f"direct API probing from Beta finds nothing of Alpha's (leaks={res['leaks']}, Alpha timetable -> {res['tt']})")
    # --- Alpha unaffected by Beta, data persists across sign-out / sign-in
    a.goto(B + '/departments'); a.wait_for_selector('tbody tr'); ok(a.locator('td >> text=Beta Computer Science').count() == 0 and a.locator('tbody tr').count() == 5, "Alpha still sees only its own 5 departments (not Beta's)")
    a.click('button[aria-label="Sign out"]'); a.wait_for_selector('[role=tab]')
    a.fill('label:has-text("E-mail") input', 'alice@alpha.edu'); a.fill('label:has-text("Password") input', 'wrong-password'); a.click('button[type=submit]'); a.wait_for_selector('[role=alert]'); ok('Incorrect' in a.locator('[role=alert]').inner_text(), 'wrong password is refused on sign-in')
    a.fill('label:has-text("Password") input', 'password123'); a.click('button[type=submit]'); a.wait_for_selector('h1:has-text("Departments")'); a.goto(B); a.wait_for_selector('text=Workload Summary')
    ok(a.locator('.stat .v').nth(1).inner_text() == '15', 'existing user signs in again and finds their data')
    # duplicate sign-up e-mail sends the person to Sign in
    a.click('button[aria-label="Sign out"]'); a.wait_for_selector('[role=tab]'); a.click('[role=tab]:has-text("Create account")')
    a.fill('label:has-text("College") input', 'Another'); a.fill('label:has-text("Your name") input', 'Alice Again'); a.fill('label:has-text("E-mail") input', 'alice@alpha.edu'); a.fill('label:has-text("Password (at least") input', 'password123'); a.fill('label:has-text("Confirm password") input', 'password123'); a.click('button[type=submit]')
    a.wait_for_selector('[role=alert]'); ok('already exists' in a.locator('[role=alert]').inner_text() and a.locator('[role=tab].on').inner_text() == 'Sign in', 'sign-up with an existing e-mail says so and switches to Sign in')
    # password mismatch
    a.click('[role=tab]:has-text("Create account")'); a.fill('label:has-text("Confirm password") input', 'different'); a.fill('label:has-text("College") input', 'X Y'); a.fill('label:has-text("Your name") input', 'Zed Z'); a.fill('label:has-text("E-mail") input', 'zed@x.io'); a.fill('label:has-text("Password (at least") input', 'password123'); a.click('button[type=submit]')
    a.wait_for_selector('[role=alert]'); ok('do not match' in a.locator('[role=alert]').inner_text(), 'mismatched passwords are caught')
    ok(len(errs) == 0, 'no unexpected browser errors: ' + str(errs[:3]))
    b.close()
print(sum(l.startswith('PASS') for l in log), 'passed', sum(l.startswith('FAIL') for l in log), 'failed')
