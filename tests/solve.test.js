/* اختبارات محلل جدول يوم الامتحان (solveClassPlan)
   التشغيل: node tests/solve.test.js
   - يحمّل بيانات المدرسة الحقيقية من school.xml (windows-1256)
   - يستخرج دوال المحلل من index.html و app/src/main/assets/index.html
   - يتحقق أن مادة الامتحان لا تتكرر في نفس اليوم مطلقاً */
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.resolve(__dirname, "..");

let failures = 0, checks = 0;
function ok(cond, msg){
  checks++;
  if(!cond){ failures++; console.log("  FAIL: " + msg); }
}

/* ---------- استخراج دالة من نص HTML بمطابقة الأقواس ---------- */
function extractFn(src, name){
  const start = src.indexOf("function " + name + "(");
  if(start < 0) throw new Error("function not found: " + name);
  let i = src.indexOf("{", start);
  let depth = 0, inS = null, inLine = false, inBlock = false;
  for(let j = i; j < src.length; j++){
    const c = src[j], n = src[j + 1];
    if(inLine){ if(c === "\n") inLine = false; continue; }
    if(inBlock){ if(c === "*" && n === "/"){ inBlock = false; j++; } continue; }
    if(inS){
      if(c === "\\"){ j++; continue; }
      if(c === inS) inS = null;
      continue;
    }
    if(c === "/" && n === "/"){ inLine = true; j++; continue; }
    if(c === "/" && n === "*"){ inBlock = true; j++; continue; }
    if(c === '"' || c === "'" || c === "`"){ inS = c; continue; }
    if(c === "{") depth++;
    else if(c === "}"){
      depth--;
      if(depth === 0) return src.slice(start, j + 1);
    }
  }
  throw new Error("unterminated function: " + name);
}

/* ---------- بيانات المدرسة الحقيقية (نفس قواعد استيراد التطبيق) ---------- */
function loadSchool(){
  const xml = new TextDecoder("windows-1256").decode(fs.readFileSync(path.join(ROOT, "school.xml")));
  const subj = {}, cls = {}, teach = {}, lesson = {};
  for(const m of xml.matchAll(/<subject id="([^"]+)" name="([^"]*)"/g)) subj[m[1]] = m[2];
  for(const m of xml.matchAll(/<class id="([^"]+)" name="([^"]*)"/g)) cls[m[1]] = m[2];
  for(const m of xml.matchAll(/<teacher id="([^"]+)" name="([^"]*)"/g)) teach[m[1]] = m[2];
  for(const m of xml.matchAll(/<lesson id="([^"]+)" classids="([^"]*)" subjectid="([^"]*)"[^>]*teacherids="([^"]*)"/g))
    lesson[m[1]] = {cls: m[2], subj: m[3], teacher: (m[4] || "").split(",")[0]};
  const tlist = [];
  for(const m of xml.matchAll(/<card lessonid="([^"]+)"[^>]*period="(\d+)"[^>]*days="(\d{5})"/g)){
    const L = lesson[m[1]];
    if(!L || !L.teacher) continue;
    let t = tlist.find(z => z.id === L.teacher);
    if(!t){ t = {id: L.teacher, name: teach[L.teacher] || "t", cells: {}}; tlist.push(t); }
    const per = +m[2], days = m[3];
    L.cls.split(",").forEach(cid => {
      const cn = cls[cid];
      if(!cn) return;
      for(let d = 0; d < 5; d++) if(days.charAt(d) === "1")
        t.cells[d + "-" + per] = {cls: cn, subj: subj[L.subj] || ""};
    });
  }
  return {classes: Object.values(cls).filter(Boolean), teachers: tlist};
}

/* ---------- بناء واجهة المحلل من ملف HTML ---------- */
function buildSolver(htmlFile, school){
  const html = fs.readFileSync(path.join(ROOT, htmlFile), "utf8");
  const names = ["normAr", "clone", "splitCls", "normalizePeriodCells", "baseClassDay",
    "subjectTeacherFor", "isArtSubject", "isSportSubject", "sameSubject", "solveClassPlan"];
  const code = names.map(n => extractFn(html, n)).join("\n");
  const pre = "var CLASSES = " + JSON.stringify(school.classes) + ";\n" +
              "var teachers = {list: " + JSON.stringify(school.teachers) + "};\n" +
              "function teacherById(id){ for(var i=0;i<teachers.list.length;i++) if(teachers.list[i].id===id) return teachers.list[i]; return null; }\n";
  return new Function(pre + code + "\nreturn {solveClassPlan:solveClassPlan, baseClassDay:baseClassDay, sameSubject:sameSubject};")();
}

/* ---------- أدوات مساعدة ---------- */
function subjectCount(after, subj, sameSubject){
  let n = 0;
  for(let p = 1; p <= 6; p++){
    const c = after[p];
    if(c && sameSubject(c.subj, subj)) n++;
  }
  return n;
}
function gridFor(api, day, clsName){
  const g = api.baseClassDay(day);
  const out = {};
  for(const k of Object.keys(g)) out[k] = g[k];
  if(!out[clsName]) out[clsName] = {};
  return out;
}

const school = loadSchool();
const targets = [
  ["index.html", buildSolver("index.html", school)],
  ["app/src/main/assets/index.html", buildSolver("app/src/main/assets/index.html", school)]
];

/* كلاسات اللقطة: الخامس العلمي ج / الخامس العلمي ب */
const clsJ = school.classes.find(n => n.includes("خامس") && n.includes("علمي") && n.endsWith("ج"));
const clsB = school.classes.find(n => n.includes("خامس") && n.includes("علمي") && n.endsWith("ب"));
if(!clsJ || !clsB) throw new Error("screenshot classes not found in school.xml");

for(const [file, api] of targets){
  console.log("=== " + file + " ===");

  /* 1) سيناريو اللقطة: الامتحان بحصة درس المادة نفسها → صفر تغيير، صفر إلغاء */
  console.log("1) exam during the subject's own lesson (screenshot cases)");
  for(const [clsName, period] of [[clsJ, 3], [clsB, 3], [clsJ, 5]]){
    const g = gridFor(api, 0, clsName);
    const subj = g[clsName][period].subj;
    const r = api.solveClassPlan(g, clsName, period, subj, null);
    const tag = clsName + " / " + subj + " @p" + period;
    ok(r.status === "solved", tag + " -> solved (got " + r.status + ")");
    if(r.status !== "solved") continue;
    ok(r.moves.length === 0, tag + " -> no moves (got " + JSON.stringify(r.moves) + ")");
    ok(r.cancelled.length === 0, tag + " -> no cancellations (got " + JSON.stringify(r.cancelled) + ")");
    ok(subjectCount(r.after, subj, api.sameSubject) === 1, tag + " -> subject appears exactly once");
    let unchanged = true;
    for(let p = 1; p <= 6; p++){
      if(p === period){
        if(!r.after[p] || r.after[p].tag !== "exam" || r.after[p].subj !== subj) unchanged = false;
      } else {
        const b = r.before[p], a = r.after[p];
        if(!a || a.subj !== b.subj || a.teacherId !== b.teacherId || a.tag) unchanged = false;
      }
    }
    ok(unchanged, tag + " -> whole day unchanged except exam replacing the lesson");
  }

  /* 2) مادة الامتحان تُدرَّس بحصة أخرى في نفس اليوم → الدرس يُحذف «يغطيه الامتحان» */
  console.log("2) exam subject taught at another period that day");
  {
    const g = gridFor(api, 0, clsJ);
    const subj = g[clsJ][3].subj;          // عربي بحصة 3
    const r = api.solveClassPlan(g, clsJ, 2, subj, null);   // الامتحان بحصة 2
    ok(r.status === "solved", "solved");
    if(r.status === "solved"){
      ok(subjectCount(r.after, subj, api.sameSubject) === 1, "subject appears exactly once (the exam)");
      const abs = r.cancelled.filter(x => x.absorbed);
      ok(abs.length === 1 && abs[0].period === 3 && api.sameSubject(abs[0].subject, subj),
        "the p3 lesson is recorded as absorbed (got " + JSON.stringify(r.cancelled) + ")");
      ok(r.after[2] && r.after[2].tag === "exam", "exam cell at p2");
    }
  }

  /* 3) مادة الامتحان غير مُدرَّسة ذلك اليوم → ما توجد إضافات مغطاة */
  console.log("3) exam subject not taught that day");
  {
    const g0 = gridFor(api, 0, clsJ);
    const day0 = new Set([1, 2, 3, 4, 5, 6].map(p => (g0[clsJ][p] || {}).subj));
    let other = null;
    for(let d = 1; d < 5 && !other; d++){
      const gd = api.baseClassDay(d);
      if(!gd[clsJ]) continue;
      for(const p of Object.keys(gd[clsJ])){
        const s = gd[clsJ][p].subj;
        if(s && !day0.has(s)){ other = s; break; }
      }
    }
    ok(!!other, "found a subject not taught on that day (" + other + ")");
    if(other){
      const r = api.solveClassPlan(gridFor(api, 0, clsJ), clsJ, 3, other, null);
      ok(r.status === "solved", "solved");
      if(r.status === "solved"){
        ok(subjectCount(r.after, other, api.sameSubject) === 1, "exam subject appears exactly once");
        ok(r.cancelled.filter(x => x.absorbed).length === 0, "nothing absorbed");
      }
    }
  }

  /* 4) حذف قسري لدرس غطاه الامتحان → مسار عادي بلا حل وهمي */
  console.log("4) forced cancel pointing at an absorbed lesson");
  {
    const g = gridFor(api, 0, clsJ);
    const subj = g[clsJ][3].subj;
    const r = api.solveClassPlan(g, clsJ, 3, subj, 3);
    ok(r.status === "solved", "solved via normal path");
    if(r.status === "solved"){
      ok(r.cancelled.length === 0, "no bogus cancellation recorded");
      ok(subjectCount(r.after, subj, api.sameSubject) === 1, "subject appears exactly once");
    }
  }

  /* 5) حذف قسري لدرس حقيقي مع درس مغطى → السجلان موجودان */
  console.log("5) forced cancel of a real lesson alongside an absorbed one");
  {
    const g = gridFor(api, 0, clsJ);
    const subj = g[clsJ][3].subj;
    const r = api.solveClassPlan(g, clsJ, 2, subj, 6);
    ok(r.status === "solved", "solved");
    if(r.status === "solved"){
      ok(subjectCount(r.after, subj, api.sameSubject) === 1, "subject appears exactly once");
      ok(r.cancelled.some(x => x.period === 6 && !x.absorbed), "p6 cancellation recorded");
      ok(r.cancelled.some(x => x.period === 3 && x.absorbed), "p3 absorbed recorded");
    }
  }

  /* 5ب) سيناريو اللقطة: الامتحان بحصة مختلفة عن حصة المادة واليوم ممتلئ (6 حصص)
     يجب أن يُغطّى درس المادة وتُستغل حصته لنقل الدرس المزاح بلا أي إلغاء (لا تُلغى الرياضة) */
  console.log("5b) exam at another period on a full day (Arabic p1, exam p3)");
  {
    const clsA = school.classes.find(n => n.includes("خامس") && n.includes("علمي") && n.endsWith("أ"));
    ok(!!clsA, "class الخامس العلمي أ exists");
    if(clsA){
      const g = gridFor(api, 0, clsA);
      const subj = g[clsA][1].subj;
      ok(api.sameSubject(subj, "عربي"), "p1 is the exam subject Arabic (" + subj + ")");
      const r = api.solveClassPlan(g, clsA, 3, subj, null);
      ok(r.status === "solved", "solved without cancelling any real lesson");
      if(r.status === "solved"){
        ok(subjectCount(r.after, subj, api.sameSubject) === 1, "Arabic appears only as the exam");
        ok(r.after[3] && r.after[3].tag === "exam", "exam placed at chosen p3");
        ok(r.cancelled.length === 1 && r.cancelled[0].absorbed && r.cancelled[0].period === 1, "only p1 Arabic absorbed");
        ok(!r.cancelled.some(x => !x.absorbed), "no real lesson cancelled (sport stays)");
        ok(r.after[1] && r.after[1].subj === g[clsA][3].subj, "p3 lesson moved into the freed p1");
        ok(r.after[5] && r.after[5].subj === g[clsA][5].subj, "sport lesson remains at p5");
      }
    }
  }

  /* 6) المسح الكامل: كل صف × يوم × حصة × مادة تُدرَّس ذلك اليوم */
  console.log("6) full sweep: every class/day/period/taught-subject");
  let sweepCases = 0, sweepSolved = 0, sweepNeedsCancel = 0, sweepDup = 0;
  for(const clsName of school.classes){
    for(let day = 0; day < 5; day++){
      const g = gridFor(api, day, clsName);
      const daySubs = new Set();
      for(let p = 1; p <= 6; p++){ const c = g[clsName][p]; if(c && c.subj) daySubs.add(c.subj); }
      for(const subj of daySubs){
        for(let period = 1; period <= 6; period++){
          sweepCases++;
          const r = api.solveClassPlan(g, clsName, period, subj, null);
          if(r.status === "solved"){
            sweepSolved++;
            if(subjectCount(r.after, subj, api.sameSubject) !== 1){
              sweepDup++;
              if(sweepDup <= 5) console.log("  DUP: " + clsName + " day" + day + " p" + period + " " + subj);
            }
          } else {
            sweepNeedsCancel++;
            ok(Array.isArray(r.options) && r.options.length > 0, "needs_cancel has options");
            ok(!r.options.some(o => api.sameSubject(o.subject, subj)), "options never offer the exam subject");
          }
        }
      }
    }
  }
  console.log("   cases=" + sweepCases + " solved=" + sweepSolved + " needs_cancel=" + sweepNeedsCancel + " duplicates=" + sweepDup);
  ok(sweepCases > 0, "sweep ran");
  ok(sweepDup === 0, "zero duplicate exam-subject cases across full sweep");
}

console.log("\n" + (failures === 0 ? "ALL PASS" : "FAILURES: " + failures) + " (" + checks + " checks)");
process.exit(failures === 0 ? 0 : 1);
