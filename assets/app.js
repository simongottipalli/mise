(function () {
  "use strict";

  // Browser storage can be unavailable (private mode etc.), so never let it break the page.
  var store = {
    get: function (key) { try { return JSON.parse(localStorage.getItem(key)); } catch (e) { return null; } },
    set: function (key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) {} }
  };

  // ---------- Home page: search and tag filter ----------
  var search = document.querySelector(".search");
  if (search) {
    var cards = Array.prototype.slice.call(document.querySelectorAll(".card"));
    var tagBar = document.querySelector(".tag-filter");
    var empty = document.querySelector(".empty");
    var params = new URLSearchParams(location.search);
    var activeTag = params.get("tag");
    var onlyTried = params.get("tried") === "1";
    var onlyDrafts = params.get("draft") === "1";

    var counts = {};
    cards.forEach(function (card) {
      (card.dataset.tags || "").split("|").filter(Boolean).forEach(function (t) {
        counts[t] = (counts[t] || 0) + 1;
      });
    });
    var tags = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a] || a.localeCompare(b); });

    function updateUrl() {
      var url = new URL(location.href);
      if (activeTag) url.searchParams.set("tag", activeTag); else url.searchParams.delete("tag");
      if (onlyTried) url.searchParams.set("tried", "1"); else url.searchParams.delete("tried");
      if (onlyDrafts) url.searchParams.set("draft", "1"); else url.searchParams.delete("draft");
      history.replaceState(null, "", url);
    }

    if (cards.some(function (card) { return card.hasAttribute("data-tried"); })) {
      var triedButton = document.createElement("button");
      triedButton.type = "button";
      triedButton.className = "tried-filter";
      triedButton.textContent = "✓ Tried";
      triedButton.setAttribute("aria-pressed", String(onlyTried));
      triedButton.addEventListener("click", function () {
        onlyTried = !onlyTried;
        triedButton.setAttribute("aria-pressed", String(onlyTried));
        updateUrl();
        filter();
      });
      tagBar.appendChild(triedButton);
    }

    if (cards.some(function (card) { return card.hasAttribute("data-draft"); })) {
      var draftButton = document.createElement("button");
      draftButton.type = "button";
      draftButton.className = "draft-filter";
      draftButton.textContent = "✎ Drafts";
      draftButton.setAttribute("aria-pressed", String(onlyDrafts));
      draftButton.addEventListener("click", function () {
        onlyDrafts = !onlyDrafts;
        draftButton.setAttribute("aria-pressed", String(onlyDrafts));
        updateUrl();
        filter();
      });
      tagBar.appendChild(draftButton);
    }

    tags.forEach(function (tag) {
      var button = document.createElement("button");
      button.type = "button";
      button.textContent = tag;
      button.setAttribute("aria-pressed", String(tag === activeTag));
      button.addEventListener("click", function () {
        activeTag = activeTag === tag ? null : tag;
        Array.prototype.forEach.call(tagBar.querySelectorAll("button:not(.tried-filter):not(.draft-filter)"), function (b) {
          b.setAttribute("aria-pressed", String(b.textContent === activeTag));
        });
        updateUrl();
        filter();
      });
      tagBar.appendChild(button);
    });
    if (!tagBar.children.length) tagBar.hidden = true;

    function filter() {
      var words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
      var shown = 0;
      cards.forEach(function (card) {
        var text = card.dataset.search || "";
        var cardTags = (card.dataset.tags || "").split("|");
        var match = words.every(function (w) { return text.indexOf(w) !== -1; }) &&
                    (!activeTag || cardTags.indexOf(activeTag) !== -1) &&
                    (!onlyTried || card.hasAttribute("data-tried")) &&
                    (!onlyDrafts || card.hasAttribute("data-draft"));
        card.hidden = !match;
        if (match) shown++;
      });
      if (empty && cards.length) empty.hidden = shown > 0;
    }

    search.addEventListener("input", filter);
    filter();
  }

  // ---------- Recipe page ----------
  var body = document.querySelector(".recipe-body");
  if (!body) return;

  // Elements between a heading (h2#id) and the next h2.
  function section(id) {
    var heading = document.getElementById(id);
    var items = [];
    if (!heading) return { heading: null, items: items };
    for (var el = heading.nextElementSibling; el && el.tagName !== "H2"; el = el.nextElementSibling) {
      items.push(el);
    }
    return { heading: heading, items: items };
  }

  // Ingredients: tap to tick off; remembered for a few hours.
  var key = "ticked:" + location.pathname;
  var saved = store.get(key);
  var ticked = saved && Date.now() - saved.at < 6 * 3600 * 1000 ? saved.items : [];
  var ingredientItems = [];
  section("ingredients").items.forEach(function (el) {
    if (el.tagName === "UL") {
      el.classList.add("checklist");
      Array.prototype.forEach.call(el.children, function (li) { ingredientItems.push(li); });
    }
  });
  ingredientItems.forEach(function (li, i) {
    if (ticked.indexOf(i) !== -1) li.classList.add("done");
    li.setAttribute("role", "checkbox");
    li.setAttribute("aria-checked", String(li.classList.contains("done")));
    li.addEventListener("click", function () {
      li.classList.toggle("done");
      li.setAttribute("aria-checked", String(li.classList.contains("done")));
      var now = [];
      ingredientItems.forEach(function (item, j) { if (item.classList.contains("done")) now.push(j); });
      store.set(key, { at: Date.now(), items: now });
    });
  });

  // Steps: tap to highlight where you are.
  var steps = body.querySelectorAll("ol > li");
  Array.prototype.forEach.call(steps, function (li) {
    li.addEventListener("click", function () {
      var wasCurrent = li.classList.contains("current");
      Array.prototype.forEach.call(steps, function (s) { s.classList.remove("current"); });
      if (!wasCurrent) li.classList.add("current");
    });
  });

  // Hide the Notes heading while there are no notes yet.
  var notes = section("notes");
  if (notes.heading && notes.items.every(function (el) { return !el.textContent.trim(); })) {
    notes.heading.hidden = true;
  }

  // Keep the screen awake while cooking (Safari 16.4+, Chrome, Edge).
  var wakeButton = document.querySelector(".wake-button");
  if (wakeButton && "wakeLock" in navigator) {
    var lock = null;
    var wanted = false;
    wakeButton.hidden = false;
    wakeButton.setAttribute("aria-pressed", "false");

    function request() {
      navigator.wakeLock.request("screen").then(function (l) {
        lock = l;
        wakeButton.setAttribute("aria-pressed", "true");
        wakeButton.textContent = "Screen stays on";
        l.addEventListener("release", function () {
          if (!wanted) {
            wakeButton.setAttribute("aria-pressed", "false");
            wakeButton.textContent = "Keep screen on";
          }
        });
      }).catch(function () { wanted = false; });
    }

    wakeButton.addEventListener("click", function () {
      wanted = !wanted;
      if (wanted) request();
      else if (lock) { lock.release(); lock = null; }
    });
    // The lock is dropped when you switch apps; take it again on return.
    document.addEventListener("visibilitychange", function () {
      if (wanted && document.visibilityState === "visible") request();
    });
  }
})();
