(function () {
  "use strict";

  document.addEventListener(
    "error",
    function (event) {
      var image = event.target;
      if (!(image instanceof HTMLImageElement)) return;
      var fallback = image.dataset.imageFallback;
      if (!fallback || image.dataset.fallbackApplied === "true") return;
      image.dataset.fallbackApplied = "true";
      image.removeAttribute("srcset");
      image.src = fallback;
    },
    true
  );
})();
