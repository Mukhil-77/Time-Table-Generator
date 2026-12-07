"""Sample college (5 departments, 40 faculty, 90 subjects, 15 classes, 26 rooms) that a new workspace can load with one click."""
from sqlmodel import Session

ROM = {1: "I", 2: "II", 3: "III", 4: "IV"}
DEPS = [("CSE", "Computer Science and Engineering", "CS"), ("IT", "Information Technology", "IT"), ("AIML", "Artificial Intelligence and Machine Learning", "AM"),
        ("AIDS", "Artificial Intelligence and Data Science", "AD"), ("CSBS", "Computer Science and Business Systems", "CB")]
FACULTY = {
    "CSE": "Dr. Arun Kumar R:AK|Ms. Divya S:DS|Mr. Prakash M:PM|Dr. Lakshmi N:LN|Mr. Suresh Babu K:SBK|Ms. Meena P:MP|Dr. Rajesh T:RT|Ms. Kavitha V:KV",
    "IT": "Dr. Senthil Kumar:SK|Ms. Nithya R:NR|Mr. Vignesh A:VA|Dr. Priya Darshini:PD|Mr. Karthik S:KS|Ms. Anitha J:AJ|Mr. Gokul M:GM|Ms. Revathi B:RB",
    "AIML": "Ms. Jithumol Thankachan:JT|Mr. Pandiya Rajan G:GP|Mr. Nandhagopal S:SN|Dr. Karthick Panneerselvam:KP|Mr. Anish Antony:AA|Ms. Kiruthiga K:KK|Dr. Meera S:MS|Mr. Harish V:HV",
    "AIDS": "Dr. Ramesh Babu:RBU|Ms. Sangeetha M:SM|Mr. Dinesh Kumar:DK|Ms. Pavithra L:PL|Dr. Vimal Raj:VR|Ms. Harini S:HS|Mr. Tamilselvan P:TP|Ms. Janani K:JK",
    "CSBS": "Dr. Balaji N:BN|Ms. Keerthy R:RK|Ms. Bharani S:SB|Mr. Yogesh D:YD|Ms. Monisha R:RM|Dr. Elango C:EC|Ms. Abibharathi S:SA|Mr. Saravanan T:ST",
}
COURSES = {  # per year: 4 theory, 1 professional elective (PEC), 1 laboratory
    "CSE": {2: "Data Structures|Discrete Mathematics|Digital Principles|Object Oriented Programming|Python for Engineers|Data Structures Laboratory",
            3: "Operating Systems|Database Management Systems|Computer Networks|Theory of Computation|Web Technologies|DBMS Laboratory",
            4: "Compiler Design|Cloud Computing|Software Project Management|Cyber Security|Big Data Analytics|Cloud Computing Laboratory"},
    "IT": {2: "Programming in C++|Probability and Statistics|Computer Organization|Java Programming|Information Theory|Java Laboratory",
           3: "Software Engineering|Data Communication|Web Application Development|Mobile Computing|IoT Fundamentals|Web Development Laboratory",
           4: "Information Security|Cloud Services|Machine Learning Basics|DevOps Practices|Blockchain Technology|DevOps Laboratory"},
    "AIML": {2: "Linear Algebra for AI|Data Structures for ML|Python Programming|Statistics for ML|Database Systems|Python Laboratory",
             3: "Machine Learning|Deep Learning I|Natural Language Processing|Computer Vision Basics|Optimization Techniques|Machine Learning Laboratory",
             4: "Deep Learning II|Cloud and Big Data Analytics|Object Detection and Face Recognition|Exploratory Data Analysis|Reinforcement Learning|Deep Learning II Laboratory"},
    "AIDS": {2: "Data Science Foundations|Discrete Structures|Advanced Python|Probability Theory|Relational Databases|Data Science Laboratory",
             3: "Data Mining|Statistical Inference|Big Data Frameworks|Data Visualization|Time Series Analysis|Data Mining Laboratory",
             4: "Predictive Analytics|Text Analytics|Business Intelligence|Ethics in AI|Streaming Analytics|Analytics Laboratory"},
    "CSBS": {2: "Business Communication|Financial Accounting|Data Structures|Operations Research|Principles of Management|Programming Laboratory",
             3: "Enterprise Systems|Marketing Research|Database Technologies|Business Analytics|Supply Chain Systems|Enterprise Systems Laboratory",
             4: "Digital Transformation|Corporate Finance|Cloud Platforms|Strategic Management|Fintech Systems|Cloud Platforms Laboratory"},
}


def load_demo(s: Session, tenant_id: int, models) -> dict:
    """Insert the sample college into one workspace. `models` = (Department, Room, ClassGroup, Subject, Faculty)."""
    Department, Room, ClassGroup, Subject, Faculty = models
    rooms = []
    for i in range(16):
        r = Room(tenant_id=tenant_id, name=f"Room {301 + i}", type="classroom", capacity=60, building="Main Block")
        s.add(r)
        rooms.append(r)
    for i in range(10):
        s.add(Room(tenant_id=tenant_id, name=f"Lab {i + 1}", type="lab", capacity=40, building="Lab Block"))
    s.flush()
    ri, counts = 0, {"departments": 0, "faculty": 0, "subjects": 0, "classes": 0}
    for code, name, dp in DEPS:
        dep = Department(tenant_id=tenant_id, code=code, name=name)
        s.add(dep)
        s.flush()
        fac = []
        for x in FACULTY[code].split("|"):
            nm, ab = x.split(":")
            f = Faculty(tenant_id=tenant_id, abbr=ab, name=nm, dept_id=dep.id, email=f"{ab.lower()}@example.edu")
            s.add(f)
            fac.append(f)
        s.flush()
        counts["departments"] += 1
        counts["faculty"] += len(fac)
        for y in (2, 3, 4):
            for i, nm in enumerate(COURSES[code][y].split("|")):
                lab = i == 5
                ids = [fac[(i + 2 * y) % 8].id, fac[(i + 2 * y + (1 if lab else 3)) % 8].id]
                s.add(Subject(tenant_id=tenant_id, code=f"U21{dp}{y}{i + 1:02d}", name=nm, dept_id=dep.id, year=y, type="L" if lab else "T", category="L" if lab else ("PEC" if i == 4 else "T"),
                              hours=4, credits=2 if lab else 3, joint=lab, faculty_ids=ids))
                counts["subjects"] += 1
            mentor = FACULTY[code].split("|")[y].split(":")[0]
            s.add(ClassGroup(tenant_id=tenant_id, dept_id=dep.id, year=y, section="A", strength=60, room_id=rooms[ri].id, hall=f"{ROM[y]} {code}",
                             mentor=f"{mentor}, Assistant Professor I / {code}", semester_text=f"{ROM[y]} / S{2 * y - 1} (Even)"))
            ri += 1
            counts["classes"] += 1
    s.commit()
    return counts
