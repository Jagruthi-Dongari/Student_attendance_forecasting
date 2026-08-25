(() => {
  "use strict";
  const root = document.querySelector("#app");
  let state = window.__INITIAL_PACKET__,
    csrf = state.csrf_token || "",
    charts = [];
  const e = (v) =>
    String(v ?? "").replace(
      /[&<>'"]/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          "'": "&#39;",
          '"': "&quot;",
        })[c],
    );
  const a = (v) => (Array.isArray(v) ? v : []),
    o = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {}),
    pct = (v) => (isFinite(Number(v)) ? `${e(v)}%` : "—");
  const badge = (s) =>
    `<span class="badge ${s === "Safe" ? "safe" : s === "At Risk" ? "risk" : s === "Critical" || s === "Pending" ? "critical" : "neutral"}">${e(s || "Unknown")}</span>`;
  const empty = (s) => `<p class="empty-state">${e(s)}</p>`,
    metric = (l, v, n = "", t = "blue") =>
      `<div class="metric ${t}"><span>${e(l)}</span><strong>${e(v)}</strong>${n ? `<small>${n}</small>` : ""}</div>`;
  const title = (x, h, s = "", action = "") =>
    `<div class="page-title"><div><span class="eyebrow">${e(x)}</span><h1>${e(h)}</h1>${s ? `<p>${e(s)}</p>` : ""}</div>${action}</div>`;
  const panel = (body, h = "", s = "", c = "") =>
    `<section class="panel ${c}">${h ? `<div class="panel-head"><h2>${e(h)}</h2>${s ? `<span>${e(s)}</span>` : ""}</div>` : ""}${body}</section>`;
  const opts = (xs, selected, fmt = (x) => x) =>
    a(xs)
      .map(
        (x) =>
          `<option value="${e(x)}"${String(x) === String(selected) ? " selected" : ""}>${e(fmt(x))}</option>`,
      )
      .join("");
  const chart = (mode, h = [], f = [], d = {}) =>
    `<div class="chart-wrap"><canvas data-chart="${mode}" data-h='${e(JSON.stringify(h))}' data-f='${e(JSON.stringify(f))}' data-d='${e(JSON.stringify(d))}'></canvas></div>`;
  const nav = {
    student: [
      ["/student", "⌂", "Dashboard"],
      ["/student/attendance", "✓", "My Attendance"],
      ["/student/forecast", "⌁", "Forecast"],
      ["/student/alerts", "!", "Alerts"],
      ["/student/target-planner", "◎", "Target Planner"],
    ],
    faculty: [
      ["/faculty", "⌂", "Dashboard"],
      ["/faculty/daily-attendance", "✓", "Daily Attendance"],
      ["/faculty/forecast", "⌁", "Forecast"],
      ["/faculty/alerts", "!", "Risk Alerts"],
    ],
    admin: [
      ["/admin", "⌂", "Dashboard"],
      ["/admin/students", "♙", "Manage Students"],
      ["/admin/faculty", "♟", "Manage Faculty"],
    ],
  };
  function shell(body) {
    let u = o(state.auth);
    if (!u.authenticated || state.page === "login") return body;
    let links = a(nav[u.role])
      .map(
        ([href, i, l]) =>
          `<a href="${href}" data-link class="${location.pathname === href || (href !== `/${u.role}` && location.pathname.startsWith(href + "/")) ? "active" : ""}">${i} <span>${l}</span></a>`,
      )
      .join("");
    return `<div class="shell"><aside class="sidebar"><div class="brand"><div class="brand-icon">AF</div><div><b>Attendance</b><span>Forecasting AI</span></div></div><nav>${u.role !== "admin" ? '<button class="sidebar-profile-link" data-profile>☺ <span>Profile</span></button>' : ""}${links}</nav><button class="sidebar-logout" data-logout>↪ <span>Logout</span></button></aside><main class="main"><header class="topbar"><div class="crumb">Student Attendance Forecasting</div>${u.role === "admin" ? `<div class="profile">● ${e(u.name)}<small>Admin</small></div>` : ""}</header>${a(
      state.messages,
    )
      .map((m) => `<div class="toast ${e(m.category)}">${e(m.message)}</div>`)
      .join("")}${body}</main></div>`;
  }
  function login() {
    return `<div class="login-page"><div class="login-art"><div class="login-mark">🎓</div><h1>Student Attendance<br>Forecasting System</h1><p>Smarter attendance. Better forecasting.</p></div><form class="login-card" action="/login" method="post"><input type="hidden" name="csrf_token" value="${e(csrf)}"><h2>Welcome</h2><p>Sign in below</p><div class="roles">${["student", "faculty", "admin"].map((r, i) => `<label class="role-card"><input type="radio" name="role" value="${r}"${i ? "" : " checked"}><span>${r[0].toUpperCase() + r.slice(1)}</span></label>`).join("")}</div><label>Email / Username</label><input name="email" type="email" required><label>Password</label><input name="password" type="password" required><button class="primary wide" type="submit">Log in</button><small class="hint">Student temporary password = Student ID. Faculty uses the supplied faculty password.</small>${a(
      state.messages,
    )
      .map(
        (m) =>
          `<div class="login-error ${e(m.category)}">${e(m.message)}</div>`,
      )
      .join("")}</form></div>`;
  }
  function studentDash(d) {
    let s = o(d.student),
      h = a(d.daily_history),
      f = a(d.forecast),
      r = d.risk || "Unknown";
    return (
      title(
        "Student Dashboard",
        `Welcome, ${s.student_name || "Student"} 👋`,
        "",
        '<a href="/student/forecast" class="outline" data-link>View Forecast →</a>',
      ) +
      `<div class="cards four">${metric("Current Attendance", pct(d.current), "Latest 7-day block", "green")}${metric("Overall Attendance", pct(d.overall), "Day-wise record")}${metric("Predicted Attendance", pct(d.predicted), "Next 27-day average", "orange")}${metric("Risk Status", r, "Forecast-based", r === "Safe" ? "green" : r === "At Risk" ? "orange" : "red")}</div><div class="grid two">${panel(h.length ? chart("history", h) : empty("No day-wise attendance history is available."), "Attendance Graph", "Daily cumulative attendance · 75% target")}${panel(f.length ? chart("forecast", [], f) : empty("No forecast is available."), "ARIMA Forecast", "Next 27 days")}</div>`
    );
  }
  function studentAttendance(d) {
    let rows = a(d.records);
    return (
      title(
        "Student Attendance",
        "My Daily Attendance",
        "View your recorded attendance day by day.",
      ) +
      `<div class="cards four">${metric("Recorded Days", d.total || 0, "Total attendance days")}${metric("Present", d.present || 0, "Days attended", "green")}${metric("Absent", d.absent || 0, "Days missed", "red")}${metric("Attendance", pct(d.percentage), "Overall day-wise percentage", Number(d.percentage) >= 75 ? "green" : "orange")}</div>` +
      panel(
        rows.length
          ? `<div class="table-scroll"><table><thead><tr><th>Day</th><th>Status</th></tr></thead><tbody>${rows.map((x) => `<tr><td>Day ${e(x.day_no)}</td><td>${Number(x.attended) === 1 ? '<span class="badge safe">Present</span>' : '<span class="badge critical">Absent</span>'}</td></tr>`).join("")}</tbody></table></div>`
          : empty("No day-wise attendance has been recorded yet."),
        "Day-wise Attendance",
        `${rows.length} day(s)`,
      )
    );
  }
  function alerts(d, faculty = false) {
    let rows = a(faculty ? d.alerts : d.alerts);
    if (faculty)
      return (
        title(
          "Faculty Alerts",
          "Risk Alerts",
          "Students whose predicted attendance is below the safe 75% threshold.",
        ) +
        panel(
          `<div class="filter-bar"><input data-search placeholder="Search student"><select data-risk><option value="">All risk levels</option><option>At Risk</option><option>Critical</option></select></div><div class="alert-list">${rows.map((x) => `<article class="alert alert-detail ${x.category === "Critical" ? "critical" : "risk"}" data-row data-key="${e(`${x.student_id} ${x.student_name}`.toLowerCase())}" data-risk-value="${e(x.category)}"><div><b>${e(x.explanation)}</b>${badge(x.category)}</div><p>${e(x.student_name)} (${e(x.student_id)}) · ${e(x.class_names)}</p><p>Overall: ${pct(x.overall)} · Predicted: ${pct(x.predicted)}</p><a href="/faculty/student/${encodeURIComponent(x.student_id)}" data-link>View student details</a></article>`).join("") || empty("No at-risk students.")}</div>`,
        )
      );
    return (
      title(
        "Student Alerts",
        "Attendance Alerts",
        "Alerts are shown separately from your dashboard.",
      ) +
      `<div class="cards three">${metric("Latest Attendance", pct(d.current), "Most recent 7-day block")}${metric("Predicted Attendance", pct(d.predicted), "Next 27-day average", "orange")}${metric("Safe Attendance Threshold", "75%", d.threshold_reached ? "Safe range reached" : `${e(d.threshold_gap)} percentage points needed`, d.threshold_reached ? "green" : "red")}</div>` +
      panel(
        `<div class="alert-list">${rows.map((x) => `<div class="alert ${e(x.type)}"><b>${e(x.title)}</b><p>${e(x.message)}</p></div>`).join("")}</div>`,
        "Alerts & Recommendations",
        `${rows.length} alert(s)`,
      )
    );
  }
  function planner(d) {
    let unavailable = Number(d.total) <= 0,
      possible = Boolean(d.achievable),
      achieved = Number(d.required_days) === 0;
    return (
      title(
        "Target Planner",
        "Attendance Target Planner",
        "Choose your target attendance and see how many future attendance days you need.",
      ) +
      `<div class="cards five planner-summary">${metric("Current Attendance", pct(d.current), "Your recorded attendance")}${metric("Days Attended", d.attended, "Attendance days completed", "green")}${metric("Total Days", d.total, "Days recorded so far")}${metric("Selected Target", pct(d.target), "Your target attendance", "orange")}${metric("Target Status", unavailable ? "Unavailable" : possible ? "Possible" : "Impossible", `Within the next ${e(d.future_days)} days`, possible ? "green" : "red")}</div><div class="planner-layout"><section class="panel planner-choice"><div class="planner-section-head"><div><h2>Set Your Target</h2><p>Choose the attendance percentage you want to achieve.</p></div><output data-target-out>${e(d.target)}%</output></div><form class="target-form" data-target><div class="target-control"><input data-target-in type="range" min="${e(d.minimum_target)}" max="${e(d.maximum_target)}" value="${e(d.target)}"${unavailable ? " disabled" : ""}><div class="range-limits"><span>${e(d.minimum_target)}%</span><span>${e(d.maximum_target)}%</span></div></div><div class="target-entry-row"><label>Target attendance</label><div class="target-number-wrap"><input data-target-in type="number" min="${e(d.minimum_target)}" max="${e(d.maximum_target)}" value="${e(d.target)}"${unavailable ? " disabled" : ""}><span>%</span></div><button class="primary"${unavailable ? " disabled" : ""}>Calculate Plan</button></div></form></section><section class="panel planner-result"><div class="planner-section-head"><div><h2>Your Attendance Plan</h2><p>Based on your recorded day-wise attendance.</p></div><span class="ai-pill">Smart Plan</span></div><div class="required-days-result ${!unavailable && !possible ? "is-impossible" : ""}"><span>${unavailable ? "Target status" : !possible ? "Selected target is" : achieved ? "Selected target is" : "Days you need to attend"}</span><strong class="${achieved || !possible ? "status-word" : ""}">${unavailable ? "—" : !possible ? "Impossible" : achieved ? "Achieved" : e(d.required_days)}</strong><small>${unavailable ? "No attendance data available" : !possible ? `within the next ${e(d.future_days)} attendance days` : achieved ? "Your current attendance is already sufficient" : "future attendance days"}</small></div><div class="alert ${possible ? "safe" : "critical"} planner-message"><b>${unavailable ? "Plan Unavailable" : achieved ? "Target Achieved" : !possible ? "Target Not Possible" : "Target Is Possible"}</b><p>${e(d.plan_message)}</p></div></section></div><section class="panel planner-limit-panel"><div class="planner-section-head"><div><h2>Upcoming Attendance Limit</h2><p>The highest result you can reach during the next ${e(d.future_days)} recorded days.</p></div><span class="ai-pill">${e(d.future_days)} Days</span></div><div class="planner-limit-grid"><div><span>Current attendance</span><strong>${pct(d.current)}</strong></div><div><span>Upcoming days</span><strong>${e(d.future_days)}</strong></div><div><span>Maximum possible</span><strong>${pct(d.maximum_possible)}</strong></div></div></section>`
    );
  }
  function forecast(d) {
    let h = a(d.daily),
      f = a(d.forecast);
    return (
      title(
        "Forecast",
        "Day-wise Attendance Forecast",
        "Compare historical and predicted attendance.",
        `<span class="ai-pill">✦ ${d.used_model ? "ARIMA(2,0,2)" : "Recent Average"}</span>`,
      ) +
      panel(
        `<label>Forecast days <select data-horizon>${opts([1, 3, 7, 14, 27], d.horizon)}</select></label>`,
        "Forecast Period",
      ) +
      panel(
        h.length ? chart("combined", h, f) : empty("No attendance history."),
        "Attendance Forecast",
      ) +
      panel(
        f.length
          ? `<div class="table-scroll"><table><thead><tr><th>Day</th><th>Date</th><th>Daily Probability</th><th>Predicted Overall</th><th>Status</th></tr></thead><tbody>${f.map((x) => `<tr><td>Day ${e(x.day)}</td><td>${e(x.date)}</td><td>${pct(x.daily_probability)}</td><td>${pct(x.prediction)}</td><td>${badge(x.prediction >= 75 ? "Safe" : x.prediction >= 60 ? "At Risk" : "Critical")}</td></tr>`).join("")}</tbody></table></div>`
          : empty("No forecast."),
        "Forecast Details",
      )
    );
  }
  function facultyDash(d) {
    let s = o(d.stats),
      x = o(d.distribution),
      has =
        d.has_attendance &&
        Number(x.safe) + Number(x.risk) + Number(x.critical) > 0;
    return (
      title(
        "Faculty Dashboard",
        "Attendance Overview",
        "Unique student performance across assigned groups.",
        '<a href="/faculty/daily-attendance" class="primary" data-link>Post Daily Attendance →</a>',
      ) +
      `<div class="cards faculty-metrics">${metric("Total Students", s.students || 0)}${metric("Average Overall Attendance", pct(s.avg || 0), "", "green")}${metric("Below 75%", s.below || 0, "", "orange")}${metric("Critical Below 60%", s.critical || 0, "", "red")}${metric("Improved This Week", s.improved || 0, "", "green")}${metric("Declined This Week", s.declined || 0, "", "red")}</div><div class="grid two">${panel(has ? chart("distribution", [], [], x) : empty("No attendance recorded."), "Attendance Distribution")}${panel(`<div class="distribution-list"><div>Safe <b>${x.safe || 0}</b></div><div>At Risk <b>${x.risk || 0}</b></div><div>Critical <b>${x.critical || 0}</b></div></div>`, "Distribution Summary")}</div>`
    );
  }
  function daily(d) {
    let ss = a(d.students),
      day = Number(d.day) || Number(d.default_day) || 1;
    return (
      title(
        "Daily Attendance",
        "Post Daily Attendance",
        "Mark every student present or absent.",
      ) +
      panel(
        ss.length
          ? `<form method="post" action="/faculty/daily-attendance"><input type="hidden" name="csrf_token" value="${e(csrf)}"><div class="daily-day-selector"><label>Attendance day<input data-day name="day" type="number" min="1" max="3650" value="${day}"></label><button type="button" class="outline" data-mark="1">Mark all present</button><button type="button" class="outline" data-mark="0">Mark all absent</button></div><div data-error></div><div class="table-scroll"><table><thead><tr><th>ID</th><th>Student</th><th>Department</th><th>Year</th><th>Section</th><th>Status</th></tr></thead><tbody>${ss
              .map((s) => {
                let status = Number(s.attended);
                return `<tr><td>${e(s.student_id)}<input type="hidden" name="student_id" value="${e(s.student_id)}"></td><td>${e(s.student_name)}</td><td>${e(s.department)}</td><td>${e(s.year)}</td><td>${e(s.section)}</td><td class="attendance-status"><input type="hidden" data-status-input name="status_${e(s.student_id)}" value="${status === 0 || status === 1 ? status : ""}"><button type="button" data-status="1" class="attendance-choice present${status === 1 ? " selected" : ""}">Present</button><button type="button" data-status="0" class="attendance-choice absent${status === 0 ? " selected" : ""}">Absent</button></td></tr>`;
              })
              .join(
                "",
              )}</tbody></table></div><div class="save-bar"><span>${ss.length} students</span><button class="primary" type="submit">Save Attendance</button></div></form>`
          : empty("No students assigned."),
        `Attendance Day ${day}`,
        d.has_existing ? "Existing entries will be updated" : "New entry",
      )
    );
  }
  function facultyForecast(d) {
    return (
      title(
        "Forecast",
        "Student Attendance Forecast",
        "Next-27-day estimates.",
      ) +
      panel(
        `<div class="filter-bar"><input data-search placeholder="Search student"><select data-risk><option value="">All risk levels</option><option>Safe</option><option>At Risk</option><option>Critical</option></select></div><div class="table-scroll"><table><thead><tr><th>ID</th><th>Name</th><th>Class</th><th>Overall</th><th>Latest</th><th>Predicted</th><th>Trend</th><th>Risk</th><th></th></tr></thead><tbody>${a(
          d.rows,
        )
          .map(
            (x) =>
              `<tr data-row data-key="${e(`${x.student_id} ${x.student_name}`.toLowerCase())}" data-risk-value="${e(x.forecast_risk)}"><td>${e(x.student_id)}</td><td>${e(x.student_name)}</td><td>${e(x.class_names)}</td><td>${pct(x.overall)}</td><td>${pct(x.latest)}</td><td>${pct(x.predicted)}</td><td>${e(x.forecast_trend)}</td><td>${badge(x.forecast_risk)}</td><td><a href="/faculty/student/${encodeURIComponent(x.student_id)}" data-link>Details</a></td></tr>`,
          )
          .join("")}</tbody></table></div>`,
      )
    );
  }
  function studentDetail(d) {
    let s = o(d.student),
      h = a(d.daily_history),
      f = a(d.forecasts),
      r = s.forecast_risk || "Unknown";
    return (
      title(
        "Student Details",
        s.student_name || "Unavailable",
        `${s.student_id || "—"} · ${s.department || "—"}`,
      ) +
      `<div class="cards four">${metric("Overall Attendance", pct(s.overall))}${metric("Latest 7 Days", pct(s.latest), "", "orange")}${metric("27-Day Prediction", pct(s.predicted), "", "green")}${metric("Risk Status", r, "", r === "Safe" ? "green" : r === "At Risk" ? "orange" : "red")}</div><div class="grid two">${panel(h.length ? chart("history", h) : empty("No history."), "Attendance Graph")}${panel(f.length ? chart("forecast", [], f) : empty("No forecast."), "ARIMA Forecast")}</div>`
    );
  }
  function adminDash(d) {
    let s = o(d.stats);
    return (
      title(
        "Admin Dashboard",
        "System Management",
        "Manage students and faculty from separate interfaces.",
      ) +
      `<div class="cards five admin-dashboard-metrics"><div class="metric blue"><span>Students</span><strong>${e(s.students || 0)}</strong><small><a href="/admin/students" data-link>Manage students →</a></small></div><div class="metric green"><span>Faculty</span><strong>${e(s.faculty || 0)}</strong><small><a href="/admin/faculty" data-link>Manage faculty →</a></small></div>${metric("Classes", s.classes || 0, "", "orange")}${metric("At-Risk Students", s.at_risk || 0, "Overall attendance below 75%", "orange")}<div class="metric orange attendance-pending-card"><span>Attendance Pending Today</span><strong>${e(s.pending_today || 0)}</strong><small>Assigned classes not submitted today</small><a class="metric-action" href="/admin/attendance-pending" data-link>View pending classes →</a></div></div><div class="grid two"><section class="panel admin-action"><h2>Manage Students</h2><p>Manage student profiles, access, and credentials.</p><a href="/admin/students" class="primary" data-link>Open Students →</a></section><section class="panel admin-action"><h2>Manage Faculty</h2><p>Manage faculty profiles, access, and credentials.</p><a href="/admin/faculty" class="primary" data-link>Open Faculty →</a></section></div>`
    );
  }
  function pending(d) {
    let xs = a(d.pending);
    return (
      title(
        "Admin · Attendance",
        "Pending Attendance",
        `Not submitted on ${d.today || "today"}.`,
      ) +
      panel(
        `<div class="table-scroll"><table><thead><tr><th>Class</th><th>Course</th><th>Faculty</th><th>Email</th><th>Group</th><th>Status</th></tr></thead><tbody>${xs.map((x) => `<tr><td>${e(x.class_id)}</td><td>${e(x.course_name)}</td><td>${e(x.faculty_name)}</td><td>${e(x.email)}</td><td>${e(x.department)} · ${e(x.year)} · ${e(x.section)}</td><td>${badge("Pending")}</td></tr>`).join("")}</tbody></table></div>`,
        "Not Submitted Today",
        `${xs.length} pending`,
      )
    );
  }
  function records(d, kind) {
    let stu = kind === "students",
      plural = stu ? "Students" : "Faculty",
      xs = a(stu ? d.students : d.faculty),
      z = o(d.options),
      f = o(d.filters),
      p = o(d.pagination);
    let filters = `<form class="admin-filters" data-filters><input type="search" name="search" value="${e(f.search)}" placeholder="Search ID, name, or email"><button class="outline" type="submit">Search</button></form>`;
    let add = `<form class="form-grid" data-add="/admin/${kind}/add"><input name="${stu ? "student_id" : "faculty_id"}" placeholder="${stu ? "Student" : "Faculty"} ID" required><input name="${stu ? "student_name" : "faculty_name"}" placeholder="${stu ? "Student" : "Faculty"} Name" required><input name="email" type="email" placeholder="Email" required><select name="department" required><option value="">Department</option>${opts(z.departments)}</select>${stu ? `<select name="year" required><option value="">Year</option>${opts(z.years, "", (x) => `Year ${x}`)}</select><select name="section" required><option value="">Section</option>${opts(z.sections)}</select>` : `<select name="course" required><option value="">Course</option>${opts(z.courses)}</select><select name="designation" required><option value="">Designation</option>${opts(z.designations)}</select>`}<input name="temporary_password" type="password" placeholder="Temporary Password" required><button class="primary">Add ${stu ? "Student" : "Faculty"}</button></form>`;
    let pagination =
      Number(p.pages) > 1
        ? `<nav class="pagination" aria-label="Records pages">${p.prev ? `<a href="${e(p.prev)}" data-link aria-label="Previous page">‹</a>` : ""}${a(
            p.numbers,
          )
            .map(
              ([number, href]) =>
                `<a href="${e(href)}" data-link class="${Number(number) === Number(p.page) ? "active" : ""}">${e(number)}</a>`,
            )
            .join(
              "",
            )}${p.next ? `<a href="${e(p.next)}" data-link aria-label="Next page">›</a>` : ""}</nav>`
        : "";
    return (
      title(
        `Admin · ${plural}`,
        `Manage ${plural}`,
        `Search, edit, add, and delete ${kind} records.`,
      ) +
      panel(
        add,
        `Add ${stu ? "Student" : "Faculty"}`,
        "Temporary password must be changed at first login",
      ) +
      panel(
        filters +
          `<div class="table-scroll"><table><tbody>${xs
            .map((x) => {
              let id = stu ? x.student_id : x.faculty_id,
                n = stu ? x.student_name : x.faculty_name;
              return `<tr><td>${e(id)}</td><td>${e(n)}</td><td>${e(x.email)}</td><td>${e(x.department)}</td><td>${badge(x.active ? "Safe" : "Inactive")}</td><td><a class="outline" href="/admin/${kind}/${encodeURIComponent(id)}/edit" data-link>Edit</a> <button data-action="/admin/${kind}/${encodeURIComponent(id)}/delete">Delete</button> <button data-action="/admin/${kind}/${encodeURIComponent(id)}/reset-password">Reset Password</button></td></tr>`;
            })
            .join("")}</tbody></table></div>${pagination}`,
        `${stu ? "Student" : "Faculty"} Records`,
        `${xs.length} shown · ${Number(p.total) || xs.length} matching`,
      )
    );
  }
  function edit(d, kind) {
    let stu = kind === "students",
      p = o(stu ? d.student : d.faculty),
      z = o(d.options),
      id = stu ? p.student_id : p.faculty_id;
    return (
      title("Admin", `Edit ${stu ? "Student" : "Faculty"}`) +
      panel(
        `<form class="edit-form" data-edit="/admin/${kind}/${encodeURIComponent(id)}/edit"><input name="return_to" value="/admin/${kind}" type="hidden"><label>Name<input name="${stu ? "student_name" : "faculty_name"}" value="${e(stu ? p.student_name : p.faculty_name)}"></label><label>Email<input name="email" value="${e(p.email)}"></label><label>Department<select name="department">${opts(z.departments, p.department)}</select></label>${stu ? `<label>Year<select name="year">${opts(z.years, p.year)}</select></label><label>Section<select name="section">${opts(z.sections, p.section)}</select></label>` : `<label>Course<select name="course">${opts(z.courses, p.course)}</select></label><label>Designation<select name="designation">${opts(z.designations, p.designation)}</select></label>`}<label>Status<select name="active"><option value="1">Active</option><option value="0"${p.active ? "" : " selected"}>Inactive</option></select></label><button class="primary">Save</button></form>`,
      )
    );
  }
  const views = {
    login,
    student_dashboard: studentDash,
    student_attendance: studentAttendance,
    student_alerts: alerts,
    student_target_planner: planner,
    student_forecast: forecast,
    faculty_dashboard: facultyDash,
    faculty_daily_attendance: daily,
    faculty_forecast: facultyForecast,
    faculty_alerts: (d) => alerts(d, true),
    faculty_student_detail: studentDetail,
    admin_dashboard: adminDash,
    admin_attendance_pending: pending,
    admin_students: (d) => records(d, "students"),
    admin_faculty: (d) => records(d, "faculty"),
    admin_edit_student: (d) => edit(d, "students"),
    admin_edit_faculty: (d) => edit(d, "faculty"),
    admin_password_reset_result: (d) =>
      title(
        "Temporary Password",
        d.temporary_password,
        `For ${d.account_name}`,
      ),
  };
  async function get(url, push = true) {
    let sep = url.includes("?") ? "&" : "?",
      r = await fetch(url + sep + "format=json", {
        headers: { Accept: "application/json" },
      });
    if (!r.ok) throw Error(await r.text());
    state = await r.json();
    csrf = state.csrf_token || csrf;
    if (push) history.pushState({}, "", url);
    render();
  }
  async function post(url, fd) {
    fd.set("csrf_token", csrf);
    let r = await fetch(url, {
      method: "POST",
      body: fd,
      headers: { Accept: "application/json", "X-CSRF-Token": csrf },
    });
    if (!r.ok) throw Error(await r.text());
    state = await r.json();
    csrf = state.csrf_token || csrf;
    return state;
  }
  function render() {
    charts.forEach((x) => x.destroy());
    charts = [];
    root.innerHTML = shell(
      (views[state.page] || (() => empty("Page unavailable.")))(o(state.data)),
    );
    bind();
    setTimeout(draw);
  }
  function bind() {
    root.querySelectorAll("[data-link]").forEach(
      (x) =>
        (x.onclick = (q) => {
          q.preventDefault();
          get(x.getAttribute("href"));
        }),
    );
    let form = root.querySelector("[data-login]");
    if (form)
      form.onsubmit = async (q) => {
        q.preventDefault();
        await post("/login", new FormData(form));
        history.replaceState(
          {},
          "",
          state.auth.authenticated ? `/${state.auth.role}` : "/login",
        );
        render();
      };
    root.querySelector("[data-logout]")?.addEventListener("click", async () => {
      if (confirm("Log out?")) {
        await post("/logout", new FormData());
        history.replaceState({}, "", "/login");
        render();
      }
    });
    root.querySelector("[data-profile]")?.addEventListener("click", profile);
    root.querySelectorAll("[data-target-in]").forEach(
      (x) =>
        (x.oninput = () => {
          root
            .querySelectorAll("[data-target-in]")
            .forEach((y) => (y.value = x.value));
          root.querySelector("[data-target-out]").textContent = x.value + "%";
        }),
    );
    root.querySelector("[data-target]")?.addEventListener("submit", (q) => {
      q.preventDefault();
      get(
        `/student/target-planner?target=${root.querySelector("[data-target-in]").value}`,
      );
    });
    root
      .querySelector("[data-horizon]")
      ?.addEventListener("change", (q) =>
        get(`/student/forecast?horizon=${q.target.value}`),
      );
    root
      .querySelector("[data-day]")
      ?.addEventListener("change", (q) =>
        get(`/faculty/daily-attendance?day=${q.target.value}`),
      );
    root
      .querySelectorAll("[data-mark]")
      .forEach(
        (b) =>
          (b.onclick = () =>
            root
              .querySelectorAll(`input[type=radio][value='${b.dataset.mark}']`)
              .forEach((x) => (x.checked = true))),
      );
    form = root.querySelector("[data-attendance]");
    if (form)
      form.onsubmit = async (q) => {
        q.preventDefault();
        let ids = [...form.querySelectorAll('[name="student_id"]')];
        if (
          ids.some(
            (x) =>
              !form.querySelector(
                `[name="status_${CSS.escape(x.value)}"]:checked`,
              ),
          )
        )
          return alert("Mark every student before saving.");
        await post("/faculty/daily-attendance", new FormData(form));
        render();
      };
    let filter = () => {
      let s = (root.querySelector("[data-search]")?.value || "").toLowerCase(),
        r = root.querySelector("[data-risk]")?.value || "";
      root
        .querySelectorAll("[data-row]")
        .forEach(
          (x) =>
            (x.hidden =
              !x.dataset.key.includes(s) || (r && x.dataset.riskValue !== r)),
        );
    };
    root.querySelector("[data-search]")?.addEventListener("input", filter);
    root.querySelector("[data-risk]")?.addEventListener("change", filter);
    form = root.querySelector("[data-filters]");
    if (form)
      form.onsubmit = (q) => {
        q.preventDefault();
        get(location.pathname + "?" + new URLSearchParams(new FormData(form)));
      };
    form = root.querySelector("[data-add]");
    if (form)
      form.onsubmit = async (q) => {
        q.preventDefault();
        if (confirm("Add this account?")) {
          await post(form.dataset.add, new FormData(form));
          render();
        }
      };
    root.querySelectorAll("[data-action]").forEach(
      (b) =>
        (b.onclick = async () => {
          if (confirm("Continue with this account action?")) {
            let f = new FormData();
            f.set("return_to", location.pathname);
            await post(b.dataset.action, f);
            render();
          }
        }),
    );
    form = root.querySelector("[data-edit]");
    if (form)
      form.onsubmit = async (q) => {
        q.preventDefault();
        await post(form.dataset.edit, new FormData(form));
        get(new FormData(form).get("return_to"), false);
      };
  }
  async function profile() {
    let p = await fetch(`/${state.auth.role}?format=json`, {
        headers: { Accept: "application/json" },
      }).then((r) => r.json()),
      d = o(p.data),
      person = d.student || d.faculty,
      student = !!d.student,
      layer = document.createElement("div");
    layer.className = "dialog-layer";
    layer.innerHTML = `<div class="profile-dialog react-dialog"><button class="profile-close">×</button><div class="profile-card-head"><div class="profile-photo-wrap">${d.profile_picture ? `<img class="profile-photo" src="/static/${e(d.profile_picture)}">` : '<div class="profile-photo-empty">No photo</div>'}<label class="profile-photo-edit">✎<input type="file" accept="image/png,image/jpeg,image/webp"></label></div><div><span class="profile-role">${student ? "Student" : "Faculty"} profile</span><h2>${e(student ? person.student_name : person.faculty_name)}</h2><p>${e(person.email)}</p></div></div><div class="profile-details">${Object.entries(
      person,
    )
      .filter(([k]) => !k.includes("password"))
      .slice(0, 8)
      .map(
        ([k, v]) =>
          `<div><span>${e(k.replaceAll("_", " "))}</span><strong>${e(v)}</strong></div>`,
      )
      .join(
        "",
      )}</div><div class="profile-footer"><button class="primary" data-password>Change Password</button></div></div>`;
    document.body.append(layer);
    let close = () => layer.remove();
    layer.querySelector(".profile-close").onclick = close;
    layer.onclick = (q) => q.target === layer && close();
    layer.querySelector("input[type=file]").onchange = async (q) => {
      if (!q.target.files[0]) return;
      let f = new FormData();
      f.set("profile_picture", q.target.files[0]);
      await post("/profile/photo", f);
      close();
      profile();
    };
    layer.querySelector("[data-password]").onclick = () => {
      close();
      password();
    };
  }
  function password() {
    let layer = document.createElement("div");
    layer.className = "dialog-layer";
    layer.innerHTML = `<div class="password-dialog react-dialog"><button class="profile-close">×</button><div class="password-dialog-head"><h2>Change Password</h2></div><form class="password-change-form"><label>Current password<input name="current_password" type="password" required></label><label>New password<input name="new_password" type="password" minlength="8" required></label><label>Confirm password<input name="confirm_password" type="password" minlength="8" required></label><div data-password-error></div><button class="primary">Change Password</button></form></div>`;
    document.body.append(layer);
    layer.querySelector(".profile-close").onclick = () => layer.remove();
    layer.querySelector("form").onsubmit = async (q) => {
      q.preventDefault();
      let result = await post(
          "/change-password",
          new FormData(q.currentTarget),
        ),
        errors = a(result.messages).filter((x) => x.category === "error");
      if (errors.length) {
        layer.querySelector("[data-password-error]").className = "login-error";
        layer.querySelector("[data-password-error]").textContent = errors
          .map((x) => x.message)
          .join(" ");
      } else {
        layer.remove();
        render();
      }
    };
  }
  function draw() {
    if (!window.Chart) return;
    root.querySelectorAll("[data-chart]").forEach((c) => {
      let m = c.dataset.chart,
        h = JSON.parse(c.dataset.h),
        f = JSON.parse(c.dataset.f),
        d = JSON.parse(c.dataset.d),
        labels,
        sets;
      if (m === "distribution") {
        charts.push(
          new Chart(c, {
            type: "doughnut",
            data: {
              labels: ["Safe", "At Risk", "Critical"],
              datasets: [
                {
                  data: [d.safe || 0, d.risk || 0, d.critical || 0],
                  backgroundColor: ["#2db77b", "#f2a93b", "#ef6262"],
                },
              ],
            },
          }),
        );
        return;
      }
      if (m === "history") {
        labels = h.map((x) => "Day " + x.day_no);
        sets = [
          {
            label: "Actual",
            data: h.map((x) => x.cum_pct),
            borderColor: "#2563eb",
          },
        ];
      } else if (m === "forecast") {
        labels = f.map((x) => "Day " + x.day);
        sets = [
          {
            label: "Predicted",
            data: f.map((x) => x.prediction),
            borderColor: "#f59e0b",
          },
        ];
      } else {
        labels = [
          ...h.map((x) => "Day " + x.day_no),
          ...f.map((x) => "Day " + x.day),
        ];
        sets = [
          {
            label: "Actual",
            data: [...h.map((x) => x.cum_pct), ...f.map(() => null)],
            borderColor: "#2563eb",
          },
          {
            label: "Predicted",
            data: [...h.map(() => null), ...f.map((x) => x.prediction)],
            borderColor: "#f59e0b",
          },
        ];
      }
      sets.push({
        label: "75% Target",
        data: labels.map(() => 75),
        borderColor: "#22c55e",
        borderDash: [6, 6],
        pointRadius: 0,
      });
      charts.push(
        new Chart(c, {
          type: "line",
          data: { labels, datasets: sets },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: { y: { min: 0, max: 100 } },
          },
        }),
      );
    });
  }
  function confirmDialog({
    title = "Confirm Action",
    message = "Are you sure you want to continue?",
    confirmLabel = "Confirm",
    danger = false,
  } = {}) {
    return new Promise((resolve) => {
      let layer = document.createElement("div");
      layer.className = "dialog-layer";
      layer.innerHTML = `<div class="logout-dialog" role="alertdialog" aria-modal="true"><div class="logout-dialog-icon">${danger ? "!" : "✓"}</div><h2>${e(title)}</h2><p>${e(message)}</p><div class="logout-dialog-actions"><button type="button" class="outline" data-cancel>Cancel</button><button type="button" class="${danger ? "confirm-logout" : "primary"}" data-confirm>${e(confirmLabel)}</button></div></div>`;
      document.body.append(layer);
      let finish = (value) => {
        layer.remove();
        resolve(value);
      };
      layer.querySelector("[data-cancel]").onclick = () => finish(false);
      layer.querySelector("[data-confirm]").onclick = () => finish(true);
      layer.onclick = (q) => q.target === layer && finish(false);
      layer.querySelector("[data-cancel]").focus();
    });
  }
  function passwordResultDialog(d) {
    let layer = document.createElement("div");
    layer.className = "dialog-layer";
    layer.innerHTML = `<div class="profile-dialog password-result-dialog" role="dialog" aria-modal="true"><button class="profile-close" type="button" aria-label="Close">×</button><div class="profile-card-head"><div class="password-card-icon">◇</div><div><span class="profile-role">Account Security</span><h2>Temporary Password Created</h2><p>Give this password securely to the account owner.</p></div></div><div class="profile-details"><div><span>Account</span><strong>${e(d.account_name)}</strong></div><div><span>Account ID</span><strong>${e(d.account_id)}</strong></div><div class="temporary-password-row"><span>Temporary password</span><strong>${e(d.temporary_password)}</strong></div></div><div class="profile-footer"><button type="button" class="outline" data-copy-password>Copy Password</button><button type="button" class="primary" data-close-result>Done</button></div></div>`;
    document.body.append(layer);
    let close = () => layer.remove();
    layer.querySelector(".profile-close").onclick = close;
    layer.querySelector("[data-close-result]").onclick = close;
    layer.onclick = (q) => q.target === layer && close();
    layer.querySelector("[data-copy-password]").onclick = async (q) => {
      await navigator.clipboard.writeText(String(d.temporary_password));
      q.currentTarget.textContent = "Copied";
    };
  }
  document.addEventListener(
    "click",
    async (q) => {
      let logout = q.target.closest("[data-logout]");
      if (logout) {
        q.preventDefault();
        q.stopImmediatePropagation();
        if (
          await confirmDialog({
            title: "Confirm Logout",
            message: "Are you sure you want to log out of your account?",
            confirmLabel: "Logout",
            danger: true,
          })
        ) {
          await post("/logout", new FormData());
          history.replaceState({}, "", "/login");
          render();
        }
        return;
      }
      let action = q.target.closest("[data-action]");
      if (action) {
        q.preventDefault();
        q.stopImmediatePropagation();
        let deleting = action.dataset.action.endsWith("/delete"),
          ok = await confirmDialog({
            title: deleting ? "Delete Account" : "Reset Password",
            message: deleting
              ? "This account and its related attendance records will be permanently deleted."
              : "Create a new temporary password for this account?",
            confirmLabel: deleting ? "Delete" : "Reset Password",
            danger: deleting,
          });
        if (ok) {
          let f = new FormData(),
            previousState = state;
          f.set("return_to", location.pathname);
          await post(action.dataset.action, f);
          if (deleting) {
            render();
          } else {
            let result = o(state.data);
            state = previousState;
            render();
            passwordResultDialog(result);
          }
        }
      }
    },
    true,
  );
  document.addEventListener(
    "submit",
    async (q) => {
      let form = q.target.closest("[data-add]");
      if (!form) return;
      q.preventDefault();
      q.stopImmediatePropagation();
      if (
        await confirmDialog({
          title: "Add Account",
          message: "Create this account with the supplied temporary password?",
          confirmLabel: "Add Account",
        })
      ) {
        await post(form.dataset.add, new FormData(form));
        render();
      }
    },
    true,
  );
  document.addEventListener(
    "submit",
    (q) => {
      let form = q.target.closest("[data-filters]");
      if (!form) return;
      q.preventDefault();
      q.stopImmediatePropagation();
      location.assign(
        location.pathname + "?" + new URLSearchParams(new FormData(form)),
      );
    },
    true,
  );
  document.addEventListener("click", (q) => {
    let button = q.target.closest("[data-status]");
    if (!button) return;
    let cell = button.closest(".attendance-status"),
      input = cell.querySelector("[data-status-input]");
    input.value = button.dataset.status;
    cell
      .querySelectorAll("[data-status]")
      .forEach((x) => x.classList.toggle("selected", x === button));
  });
  document.addEventListener(
    "click",
    (q) => {
      let button = q.target.closest("[data-mark]");
      if (!button) return;
      root
        .querySelectorAll(`[data-status="${button.dataset.mark}"]`)
        .forEach((choice) => choice.click());
    },
    true,
  );
  addEventListener("popstate", () =>
    get(location.pathname + location.search, false),
  );
  render();
})();

