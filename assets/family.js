// Family forms: add recipes, log cooks and edit the wishlist without a GitHub
// account. Requests go to the family service (window.MISE_API), which checks
// the family password and passes them on to GitHub.
(function () {
  "use strict";

  var API = String(window.MISE_API || "").replace(/\/+$/, "");
  if (!API || !window.HTMLDialogElement) return;

  var KEY = "mise-family";
  var session = load();

  function load() {
    try { return JSON.parse(localStorage.getItem(KEY)) || null; } catch (e) { return null; }
  }
  function save(value) {
    session = value;
    try {
      if (value) localStorage.setItem(KEY, JSON.stringify(value)); else localStorage.removeItem(KEY);
    } catch (e) {}
  }

  function esc(text) {
    return String(text == null ? "" : text).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  // Just enough markdown for the cookbook bot's replies: **bold** and [links](url).
  function md(text) {
    return esc(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2">$1</a>')
      .replace(/\n{2,}/g, "<br><br>");
  }
  function today() {
    var d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  // ---------- The sheet ----------
  var sheet = document.createElement("dialog");
  sheet.className = "sheet";
  document.body.appendChild(sheet);
  sheet.addEventListener("click", function (e) {
    if (e.target === sheet || e.target.closest("[data-close]")) close();
  });
  var polling = null;

  function close() {
    if (polling) { clearTimeout(polling); polling = null; }
    if (sheet.open) sheet.close();
  }

  function show(title, body, githubHref) {
    var foot = "";
    if (session) {
      foot = '<p class="sheet-foot">Signed in as <strong>' + esc(session.name) + '</strong> · ' +
             '<button type="button" class="link" data-signout>Sign out</button>' +
             (githubHref ? ' · <a href="' + esc(githubHref) + '">Use GitHub instead</a>' : "") + "</p>";
    }
    sheet.innerHTML =
      '<div class="sheet-inner"><div class="sheet-head"><h2>' + esc(title) + '</h2>' +
      '<button type="button" class="sheet-x" data-close aria-label="Close">×</button></div>' +
      body + foot + "</div>";
    var out = sheet.querySelector("[data-signout]");
    if (out) out.addEventListener("click", function () { save(null); close(); });
    if (!sheet.open) sheet.showModal();
    var first = sheet.querySelector("input:not([type=hidden]):not([type=checkbox]), textarea");
    if (first && !first.value) setTimeout(function () { first.focus(); }, 50);
  }

  function request(method, path, body) {
    var headers = { "Content-Type": "application/json" };
    if (session && session.token) headers.Authorization = "Bearer " + session.token;
    return fetch(API + path, {
      method: method,
      headers: headers,
      body: body ? JSON.stringify(body) : undefined
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (res.status === 401) { save(null); }
        if (!res.ok) {
          var err = new Error(data.error || "Something went wrong (" + res.status + ").");
          err.status = res.status;
          throw err;
        }
        return data;
      });
    }, function () {
      throw new Error("Couldn't reach the cookbook service. Check your connection and try again.");
    });
  }

  // Wire up a form inside the sheet: disable while sending, show errors inline.
  function onSubmit(handler) {
    var form = sheet.querySelector("form");
    var error = sheet.querySelector(".sheet-error");
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var button = form.querySelector("button[type=submit]");
      var label = button.textContent;
      button.disabled = true;
      button.textContent = "Sending…";
      error.hidden = true;
      handler(new FormData(form)).catch(function (err) {
        button.disabled = false;
        button.textContent = label;
        error.textContent = err.message;
        error.hidden = false;
      });
    });
  }

  var ERROR = '<p class="sheet-error" role="alert" hidden></p>';

  // ---------- Sign in ----------
  function signIn(then, githubHref) {
    show("Family sign-in",
      '<form class="sheet-form">' +
      '<p class="sheet-intro">Enter the family password once, and this phone stays signed in.</p>' +
      '<label>Your name<input name="name" autocomplete="given-name" maxlength="40" required placeholder="e.g. Mamma"></label>' +
      '<label>Family password<input name="password" type="password" autocomplete="current-password" required></label>' +
      ERROR + '<button type="submit" class="primary">Sign in</button>' +
      (githubHref ? '<p class="sheet-foot"><a href="' + esc(githubHref) + '">Use GitHub instead</a></p>' : "") +
      "</form>");
    onSubmit(function (data) {
      return request("POST", "/api/login", { name: data.get("name"), password: data.get("password") })
        .then(function (res) { save({ token: res.token, name: res.name }); then(); });
    });
  }

  // ---------- Sending and following progress ----------
  function send(payload, waiting) {
    return request("POST", "/api/submit", payload).then(function (res) {
      progress(res.issue, waiting, 0);
    }, function (err) {
      if (err.status === 401) { signIn(function () { send(payload, waiting); }); return; }
      throw err;
    });
  }

  function progress(issue, waiting, tries) {
    show("Sent ✓",
      '<div class="progress"><span class="spinner" aria-hidden="true"></span>' +
      '<p><strong>' + esc(waiting) + '</strong><br>This usually takes about a minute. ' +
      "You can close this, it carries on without you.</p></div>");
    polling = setTimeout(function check() {
      request("GET", "/api/issues/" + issue).then(function (st) {
        if (st.ok) return done(st.message);
        if (st.failed) return failed(st.message);
        if (tries++ > 60) return failed("This is taking longer than usual. Check back in a few minutes.");
        polling = setTimeout(check, 5000);
      }, function () {
        polling = setTimeout(check, 8000);
      });
    }, 8000);
  }

  function done(message) {
    var link = (message.match(/\]\((https?:[^)\s]+)\)/) || [])[1];
    show("Done!",
      '<div class="result">' + md(message.replace(/^[^\w*]+/, "")) + "</div>" +
      '<div class="sheet-actions">' +
      (link ? '<a class="primary" href="' + esc(link + (link.indexOf("?") < 0 ? "?" : "&") + "t=" + Date.now()) + '">Open</a>' : "") +
      '<button type="button" class="secondary" data-reload>Refresh this page</button></div>');
    sheet.querySelector("[data-reload]").addEventListener("click", function () {
      var url = new URL(location.href);
      url.searchParams.set("t", Date.now());
      location.href = url.toString();
    });
  }

  function failed(message) {
    show("That didn't work",
      '<div class="result">' + md(message.replace(/^⚠️\s*/, "")) + "</div>" +
      '<div class="sheet-actions"><button type="button" class="secondary" data-close>Close</button></div>');
  }

  // ---------- The forms ----------
  var forms = {
    add: function (d, gh) {
      show(d.dish ? "Recipe for " + d.dish : "Add a recipe",
        '<form class="sheet-form">' +
        '<p class="sheet-intro">Paste the link to a recipe page. Mise copies the recipe and its photo into the cookbook.</p>' +
        '<label>Recipe link<span class="with-button"><input name="link" type="url" inputmode="url" required placeholder="https://…">' +
        (navigator.clipboard && navigator.clipboard.readText ? '<button type="button" class="secondary" data-paste>Paste</button>' : "") +
        "</span></label>" +
        (d.dish ? '<p class="sheet-note">⭐ ' + esc(d.dish) + " comes off the wishlist once it's added.</p>" : "") +
        ERROR + '<button type="submit" class="primary">Add recipe</button></form>', gh);
      var paste = sheet.querySelector("[data-paste]");
      if (paste) paste.addEventListener("click", function () {
        navigator.clipboard.readText().then(function (t) { sheet.querySelector("[name=link]").value = t.trim(); }, function () {});
      });
      onSubmit(function (f) {
        return send({ kind: "add", link: f.get("link"), wish: d.wish || "", dish: d.dish || "" }, "Adding the recipe…");
      });
    },

    made: function (d, gh) {
      show("I made " + (d.title || "this"),
        '<form class="sheet-form">' +
        '<label>When?<input name="date" type="date" required value="' + today() + '" max="' + today() + '"></label>' +
        '<label class="check"><input name="approved" type="checkbox"> <span><strong>Tried &amp; approved</strong><br>' +
        "It turned out well, give it the green seal</span></label>" +
        ERROR + '<button type="submit" class="primary">Save</button></form>', gh);
      onSubmit(function (f) {
        return send({ kind: "made", recipe: d.recipe, title: d.title, date: f.get("date"),
                      approved: f.get("approved") === "on" }, "Saving to the cookbook…");
      });
    },

    wish: function (d, gh) {
      show("Add to the wishlist",
        '<form class="sheet-form">' +
        '<label>Dish<input name="dish" required maxlength="120" placeholder="e.g. Butter chicken"></label>' +
        '<label>Notes <span class="optional">(optional)</span><textarea name="notes" rows="3" maxlength="2000" placeholder="Where you had it, who recommended it…"></textarea></label>' +
        '<label>Inspiration link <span class="optional">(optional)</span><input name="link" type="url" inputmode="url" placeholder="https://…"></label>' +
        ERROR + '<button type="submit" class="primary">Add to wishlist</button></form>', gh);
      onSubmit(function (f) {
        return send({ kind: "wish", dish: f.get("dish"), notes: f.get("notes"), link: f.get("link") },
                    "Adding it to the wishlist…");
      });
    },

    unwish: function (d, gh) {
      show("Remove " + (d.dish || "this dish") + "?",
        '<form class="sheet-form"><p class="sheet-intro">It will disappear from the wishlist.</p>' +
        ERROR + '<div class="sheet-actions"><button type="button" class="secondary" data-close>Keep it</button>' +
        '<button type="submit" class="danger">Remove</button></div></form>', gh);
      onSubmit(function () {
        return send({ kind: "unwish", wish: d.wish, dish: d.dish }, "Updating the wishlist…");
      });
    }
  };

  function start(kind, data, githubHref) {
    if (!forms[kind]) return;
    if (!session) return signIn(function () { start(kind, data, githubHref); }, githubHref);
    forms[kind](data, githubHref);
  }

  document.addEventListener("click", function (e) {
    var el = e.target.closest && e.target.closest("[data-family]");
    if (!el) return;
    e.preventDefault();
    start(el.getAttribute("data-family"), {
      recipe: el.getAttribute("data-recipe"),
      title: el.getAttribute("data-title"),
      wish: el.getAttribute("data-wish"),
      dish: el.getAttribute("data-dish")
    }, el.getAttribute("href"));
  });
})();
