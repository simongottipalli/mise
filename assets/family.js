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
      var button = e.submitter || form.querySelector("button[type=submit]");
      var buttons = form.querySelectorAll("button[type=submit]");
      var label = button.textContent;
      Array.prototype.forEach.call(buttons, function (b) { b.disabled = true; });
      button.textContent = "Sending…";
      error.hidden = true;
      Promise.resolve().then(function () { return handler(new FormData(form), button); }).catch(function (err) {
        Array.prototype.forEach.call(buttons, function (b) { b.disabled = false; });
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
  function send(payload, waiting, onSent) {
    return request("POST", "/api/submit", payload).then(function (res) {
      if (onSent) onSent();
      progress(res.issue, waiting, 0);
    }, function (err) {
      if (err.status === 401) { signIn(function () { send(payload, waiting, onSent); }); return; }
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
        ERROR + '<button type="submit" class="primary">Add recipe</button>' +
        '<p class="sheet-note write-instead">No link? <button type="button" class="link" data-write>Write the recipe yourself</button></p>' +
        "</form>", gh);
      sheet.querySelector("[data-write]").addEventListener("click", function () {
        forms.write({ title: d.dish || "" }, gh && gh.replace(/template=add-recipe\.yml.*$/, "template=write-recipe.yml"));
      });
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

    write: function (d, gh) {
      var key = "mise-write:" + (d.recipe || "new");
      var kept = loadWriting(key);
      var v = kept || (d.recipe ? fromPage(d) : { title: d.title || "" });
      function field(label, name, extra) {
        return "<label><span>" + label + '</span><input name="' + name + '" value="' + esc(v[name]) + '"' + (extra || "") + "></label>";
      }
      function area(label, name, rows, placeholder) {
        return "<label><span>" + label + '</span><textarea name="' + name + '" rows="' + rows + '" placeholder="' + esc(placeholder) + '">' +
               esc(v[name]) + "</textarea></label>";
      }
      var optional = ' <span class="optional">(optional)</span>';
      show(d.recipe ? "Continue writing" : "Write a recipe",
        '<form class="sheet-form">' +
        '<p class="sheet-intro">Fill in what you have so far. Save it as a draft and finish it whenever you like.</p>' +
        (kept ? '<p class="sheet-note">Picked up what you typed last time on this phone. ' +
                '<button type="button" class="link" data-discard>Start over</button></p>' : "") +
        field("Name of the dish", "title", ' required maxlength="120" placeholder="e.g. Grandma\'s waffles"') +
        area('Ingredients <span class="optional">one per line</span>', "ingredients", 6,
             "4 eggs\n5 dl milk\nFor the topping:\n2 dl cream") +
        area('Steps <span class="optional">one per line</span>', "instructions", 6,
             "Whisk the eggs and sugar.\nAdd the rest and let it rest for 15 minutes.") +
        area("Notes" + optional, "notes", 2, "Tips, swaps, what to serve it with…") +
        '<details class="more-details"' + (v.servings || v.time || v.tags || v.description ? " open" : "") + ">" +
        "<summary>More details</summary><div class=\"sheet-form\">" +
        '<div class="two-up">' + field("Servings" + optional, "servings", ' maxlength="60" placeholder="4"') +
        field("Total time" + optional, "time", ' maxlength="60" placeholder="45 min"') + "</div>" +
        field("Tags" + optional, "tags", ' maxlength="200" placeholder="dessert, family"') +
        area("Description" + optional, "description", 2, "A line or two shown above the ingredients") +
        "</div></details>" +
        ERROR + '<div class="sheet-actions">' +
        '<button type="submit" class="secondary" value="draft">Save draft</button>' +
        '<button type="submit" class="primary" value="finish">Finish recipe</button></div></form>', gh);

      var form = sheet.querySelector("form");
      form.addEventListener("input", function () {
        var data = {};
        new FormData(form).forEach(function (value, name) { data[name] = value; });
        try { localStorage.setItem(key, JSON.stringify(data)); } catch (e) {}
      });
      var discard = sheet.querySelector("[data-discard]");
      if (discard) discard.addEventListener("click", function () {
        try { localStorage.removeItem(key); } catch (e) {}
        forms.write(d, gh);
      });
      onSubmit(function (f, button) {
        var finished = button.value === "finish";
        if (finished && !(String(f.get("ingredients")).trim() && String(f.get("instructions")).trim())) {
          throw new Error("To finish the recipe it needs both ingredients and steps. You can save it as a draft for now.");
        }
        var payload = { kind: "write", recipe: d.recipe || "", finished: finished };
        ["title", "ingredients", "instructions", "notes", "servings", "time", "tags", "description"].forEach(function (name) {
          payload[name] = f.get(name) || "";
        });
        return send(payload, finished ? "Adding the recipe to the cookbook…" : "Saving your draft…", function () {
          try { localStorage.removeItem(key); } catch (e) {}
        });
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

  // Text typed into "Write a recipe" is kept on this phone until it's sent.
  function loadWriting(key) {
    try { return JSON.parse(localStorage.getItem(key)) || null; } catch (e) { return null; }
  }

  // A draft's current text, read back from the recipe page so it can be edited.
  function fromPage(d) {
    var v = { title: d.title || "", servings: d.servings || "", time: d.time || "", tags: d.tags || "" };
    var parts = { description: [], ingredients: [], instructions: [], notes: [] };
    var current = "description";
    var body = document.querySelector(".recipe-body");
    function clean(el) { return el.textContent.replace(/\s+/g, " ").trim(); }
    Array.prototype.forEach.call(body ? body.children : [], function (el) {
      if (el.tagName === "H2") { current = parts[el.id] && el.id !== "description" ? el.id : null; return; }
      if (!current) return;  // other sections are kept as they are
      if (el.tagName === "UL" || el.tagName === "OL") {
        Array.prototype.forEach.call(el.children, function (li) {
          parts[current].push((current === "notes" && el.tagName === "UL" ? "- " : "") + clean(li));
        });
      } else if (/^H[3-6]$/.test(el.tagName) && current !== "notes" && current !== "description") {
        parts[current].push(clean(el) + ":");
      } else if (clean(el)) {
        parts[current].push(clean(el));
      }
    });
    Object.keys(parts).forEach(function (k) {
      v[k] = parts[k].join(k === "description" ? "\n\n" : "\n");
    });
    return v;
  }

  function start(kind, data, githubHref) {
    if (!forms[kind]) return;
    if (!session) return signIn(function () { start(kind, data, githubHref); }, githubHref);
    forms[kind](data, githubHref);
  }

  document.addEventListener("click", function (e) {
    var el = e.target.closest && e.target.closest("[data-family]");
    // Unknown buttons (e.g. a newer page with an older script) just follow their link.
    if (!el || !forms[el.getAttribute("data-family")]) return;
    e.preventDefault();
    var data = {};
    Object.keys(el.dataset).forEach(function (k) { data[k] = el.dataset[k]; });
    start(el.getAttribute("data-family"), data, el.getAttribute("href"));
  });
})();
