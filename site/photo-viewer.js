/*
 * Opens gallery photos inside the page, between the site's header and footer.
 * Any link inside <main> that points to an image file is picked up. Without
 * JavaScript the links still work as plain links to the image.
 */
(function () {
  "use strict";

  var IMAGE_LINK = /\.(webp|jpe?g|png|gif|avif)$/i;
  var SWIPE_DISTANCE = 50;

  var links = Array.prototype.filter.call(
    document.querySelectorAll("main a[href]"),
    function (link) {
      return IMAGE_LINK.test(link.pathname);
    }
  );

  if (!links.length) return;

  var viewer = document.createElement("section");
  viewer.className = "photo-viewer";
  viewer.setAttribute("aria-label", "Photo viewer");
  viewer.hidden = true;
  viewer.innerHTML =
    '<div class="photo-viewer-stage"><img class="photo-viewer-image" alt="" /></div>' +
    '<p class="photo-viewer-error" role="alert" hidden>This photo could not be loaded.</p>' +
    '<div class="photo-viewer-info" aria-live="polite">' +
    '<span class="photo-viewer-caption"></span>' +
    '<span class="photo-viewer-count"></span>' +
    "</div>" +
    '<button type="button" class="photo-viewer-button photo-viewer-prev" aria-label="Previous photo">' +
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 4l-8 8 8 8" /></svg></button>' +
    '<button type="button" class="photo-viewer-button photo-viewer-next" aria-label="Next photo">' +
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4l8 8-8 8" /></svg></button>' +
    '<button type="button" class="photo-viewer-button photo-viewer-close" aria-label="Close">' +
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M19 5L5 19" /></svg></button>';
  document.querySelector("main").appendChild(viewer);

  var image = viewer.querySelector(".photo-viewer-image");
  var error = viewer.querySelector(".photo-viewer-error");
  var caption = viewer.querySelector(".photo-viewer-caption");
  var count = viewer.querySelector(".photo-viewer-count");
  var prevButton = viewer.querySelector(".photo-viewer-prev");
  var nextButton = viewer.querySelector(".photo-viewer-next");
  var closeButton = viewer.querySelector(".photo-viewer-close");

  var current = 0;
  var touchStart = null;
  var pageScroll = 0;

  function captionOf(link) {
    var heading = link.querySelector("h2, h3");
    var thumb = link.querySelector("img");
    // Some captions are empty headings that hold only whitespace.
    var text = (heading && heading.textContent.trim()) || (thumb && thumb.alt) || "";
    return text.replace(/\s+/g, " ").trim();
  }

  function draw(source, isFullSize) {
    image.src = source.currentSrc || source.src;
    image.style.setProperty("--ratio", source.naturalWidth / source.naturalHeight);
    // The full photo is never stretched past its own size.
    image.style.setProperty("--max-width", isFullSize ? source.naturalWidth + "px" : "100cqw");
    image.hidden = false;
  }

  function preload(index) {
    new Image().src = links[(index + links.length) % links.length].href;
  }

  function show(index) {
    current = (index + links.length) % links.length;
    var link = links[current];
    var thumb = link.querySelector("img");
    var hasThumb = Boolean(thumb && thumb.complete && thumb.naturalWidth);
    var text = captionOf(link);

    error.hidden = true;
    image.hidden = true;
    image.alt = text || "Photo " + (current + 1);
    caption.textContent = text;
    count.textContent = links.length > 1 ? current + 1 + " / " + links.length : "";
    prevButton.hidden = nextButton.hidden = links.length < 2;

    // Show the thumbnail at once, then swap in the full photo.
    if (hasThumb) draw(thumb, false);
    viewer.classList.add("is-loading");

    var full = new Image();
    full.onload = function () {
      if (links[current] !== link) return;
      viewer.classList.remove("is-loading");
      draw(full, true);
      if (links.length > 1) {
        preload(current + 1);
        preload(current - 1);
      }
    };
    full.onerror = function () {
      if (links[current] !== link) return;
      viewer.classList.remove("is-loading");
      error.hidden = hasThumb;
    };
    full.src = link.href;
  }

  function open(index) {
    pageScroll = window.scrollY;
    // Lets the phone's Back button close the photo rather than leave the page.
    history.pushState({ photoViewer: true }, "");
    history.scrollRestoration = "manual";
    viewer.hidden = false;
    document.body.classList.add("photo-viewer-open");
    // On a screen too short for header, photo and footer, go to the photo.
    var tooShort = document.body.offsetHeight > window.innerHeight;
    window.scrollTo(0, tooShort ? viewer.getBoundingClientRect().top + window.scrollY : 0);
    show(index);
    closeButton.focus({ preventScroll: true });
  }

  function hide() {
    viewer.hidden = true;
    document.body.classList.remove("photo-viewer-open");
    history.scrollRestoration = "auto";
    window.scrollTo(0, pageScroll);
    links[current].focus({ preventScroll: true });
  }

  // Closing goes through history, so Back and the close button do the same.
  function close() {
    history.back();
  }

  links.forEach(function (link, index) {
    link.addEventListener("click", function (event) {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      open(index);
    });
  });

  prevButton.addEventListener("click", function () {
    show(current - 1);
  });
  nextButton.addEventListener("click", function () {
    show(current + 1);
  });
  closeButton.addEventListener("click", close);

  document.addEventListener("keydown", function (event) {
    if (viewer.hidden) return;
    if (event.key === "Escape") close();
    if (links.length < 2) return;
    if (event.key === "ArrowLeft") show(current - 1);
    if (event.key === "ArrowRight") show(current + 1);
  });

  window.addEventListener("popstate", function () {
    if (!viewer.hidden) hide();
  });

  viewer.addEventListener(
    "touchstart",
    function (event) {
      var zoomed = window.visualViewport && window.visualViewport.scale > 1.01;
      touchStart = event.touches.length === 1 && !zoomed ? event.touches[0] : null;
    },
    { passive: true }
  );
  viewer.addEventListener("touchend", function (event) {
    if (!touchStart || links.length < 2) return;
    var dx = event.changedTouches[0].clientX - touchStart.clientX;
    var dy = event.changedTouches[0].clientY - touchStart.clientY;
    touchStart = null;
    if (Math.abs(dx) < SWIPE_DISTANCE || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    event.preventDefault();
    show(dx < 0 ? current + 1 : current - 1);
  });
})();
