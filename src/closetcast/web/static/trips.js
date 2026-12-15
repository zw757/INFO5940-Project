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
