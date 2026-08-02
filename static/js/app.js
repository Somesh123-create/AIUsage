(function () {
  var root = document.documentElement;
  var stored = window.localStorage.getItem("theme");
  if (stored) root.setAttribute("data-theme", stored);

  function toggleTheme() {
    var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    window.localStorage.setItem("theme", next);
  }
  window.toggleTheme = toggleTheme;

  var toastRoot = document.getElementById("toast-root");
  var toastQueue = [];
  var toastShowing = false;

  function normalizeLevel(level) {
    var primary = (level || "info").toLowerCase().split(" ")[0];
    if (primary === "error") return "error";
    if (primary === "warning") return "warning";
    if (primary === "success") return "success";
    return "info";
  }

  function renderNextToast() {
    if (!toastRoot || toastQueue.length === 0) {
      toastShowing = false;
      return;
    }

    toastShowing = true;
    var next = toastQueue.shift();
    var toast = document.createElement("div");
    toast.className = "toast toast-" + normalizeLevel(next.level);
    toast.textContent = next.message;

    toastRoot.innerHTML = "";
    toastRoot.appendChild(toast);

    window.setTimeout(function () {
      toastRoot.innerHTML = "";
      renderNextToast();
    }, 2600);
  }

  function showToast(message, level) {
    if (!message) return;
    toastQueue.push({ message: String(message), level: level || "info" });
    if (!toastShowing) {
      renderNextToast();
    }
  }

  function drainDjangoMessages() {
    var container = document.getElementById("django-messages-data");
    if (!container) return;

    var nodes = container.querySelectorAll("[data-message]");
    nodes.forEach(function (node) {
      var message = node.getAttribute("data-message") || "";
      var level = node.getAttribute("data-level") || "info";
      if (message.trim()) {
        showToast(message.trim(), level);
      }
      node.remove();
    });
  }

  function drainLegacyToastData() {
    var data = document.getElementById("toast-data");
    if (!data || !data.textContent.trim()) return;
    showToast(data.textContent.trim(), "info");
    data.textContent = "";
  }
  window.showToast = showToast;

  drainDjangoMessages();
  drainLegacyToastData();

  document.body.addEventListener("htmx:afterSwap", function () {
    // Re-read both message payload channels after HTMX updates.
    drainDjangoMessages();
    drainLegacyToastData();
  });

  var notificationButton = document.getElementById("notification-bell");
  var notificationPanel = document.getElementById("notification-panel");

  if (notificationButton && notificationPanel) {
    function setNotificationPanelOpen(isOpen) {
      notificationPanel.hidden = !isOpen;
      notificationButton.setAttribute("aria-expanded", isOpen ? "true" : "false");
    }

    notificationButton.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      setNotificationPanelOpen(notificationPanel.hidden);
    });

    document.addEventListener("click", function (event) {
      if (notificationButton.contains(event.target)) {
        return;
      }
      if (!notificationPanel.hidden && !notificationPanel.contains(event.target)) {
        setNotificationPanelOpen(false);
      }
    });
  }
})();
