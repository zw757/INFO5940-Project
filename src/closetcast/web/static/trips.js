// Trip review page: city suggestions while typing (US-5.3). No inline scripts (CSP).
// After 3 letters and a short pause, matching cities from the server fill the shared
// datalist. Nothing is ever changed in the field itself: a city that isn't found stays
// as typed, and without this script the field is a plain text box.
(function () {
  var MIN_LENGTH = 3;
  var WAIT_MS = 300;
  var timer = null;
  var latest = 0;

  function fill(list, cities) {
    while (list.firstChild) {
      list.removeChild(list.firstChild);
    }
    cities.forEach(function (city) {
      var option = document.createElement("option");
      option.value = city;
      list.appendChild(option);
    });
  }

  function lookUp(field) {
    var list = field.list;
    var text = field.value.trim();
    if (!list) {
      return;
    }
    if (text.length < MIN_LENGTH) {
      fill(list, []);
      return;
    }
    var request = ++latest;
    fetch("/trips/city-suggestions?q=" + encodeURIComponent(text), {
      headers: { Accept: "application/json" },
    })
      .then(function (response) {
        return response.ok ? response.json() : [];
      })
      .then(function (cities) {
        if (request === latest && Array.isArray(cities)) {
          fill(list, cities.filter(function (c) { return typeof c === "string"; }));
        }
      })
      .catch(function () {
        /* No suggestions; the typed text stays. */
      });
  }

  document.addEventListener("input", function (event) {
    var field = event.target;
    if (!field || !field.hasAttribute || !field.hasAttribute("data-city-suggest")) {
      return;
    }
    // Picking a suggestion also fires "input"; its value is already a full city.
    if (event.inputType === "insertReplacementText" || event.inputType === undefined) {
      return;
    }
    window.clearTimeout(timer);
    timer = window.setTimeout(function () {
      lookUp(field);
    }, WAIT_MS);
  });
})();

// Trip plan: show the server-rendered swap form in a native dialog.
(function () {
  var dialog = document.getElementById("trip-swap-dialog");
  if (!dialog) {
    return;
  }
  var content = document.getElementById("trip-swap-content");
  var title = document.getElementById("trip-swap-title");
  var status = document.getElementById("trip-swap-status");
  var opener;

  document.addEventListener("htmx:beforeRequest", function (event) {
    if (event.detail.target !== content) {
      return;
    }
    var trigger = event.detail.elt;
    if (trigger.classList.contains("trip-item-edit")) {
      opener = trigger;
      content.replaceChildren();
      if (!dialog.open) {
        dialog.showModal();
      }
      title.focus();
      status.textContent = "Loading closet items…";
    } else {
      status.textContent = "Saving swap…";
    }
    status.hidden = false;
  });

  dialog.addEventListener("htmx:beforeOnLoad", function (event) {
    var form = event.detail.elt;
    if (form.dataset.tripSwapReturn && event.detail.xhr.getResponseHeader("HX-Refresh") === "true") {
      window.history.replaceState(window.history.state, "", form.dataset.tripSwapReturn);
    }
  });

  document.addEventListener("htmx:afterRequest", function (event) {
    if (event.detail.target !== content || !dialog.open) {
      return;
    }
    if (!event.detail.xhr.status) {
      status.textContent = "The connection was interrupted. Try again.";
    } else if (event.detail.failed && !content.querySelector("[role='alert']")) {
      status.textContent = "The swap couldn't be loaded. Close the picker and try again.";
    } else {
      status.hidden = true;
    }
  });

  content.addEventListener("htmx:afterSwap", function () {
    var alert = content.querySelector("[role='alert']");
    if (alert && dialog.open) {
      alert.focus();
    }
  });

  dialog.addEventListener("click", function (event) {
    if (event.target.closest("[data-trip-swap-close]")) {
      dialog.close();
    }
  });

  dialog.addEventListener("close", function () {
    if (opener) {
      opener.focus();
      opener = null;
    }
  });
})();
