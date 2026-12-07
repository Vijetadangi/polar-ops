(function () {
  var DB_NAME = "polar_ops_offline";
  var STORE_NAME = "pending_records";

  function openDb() {
    return new Promise(function (resolve, reject) {
      if (!window.indexedDB) {
        reject(new Error("IndexedDB unavailable"));
        return;
      }
      var req = window.indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = function (ev) {
        var db = ev.target.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          db.createObjectStore(STORE_NAME, { keyPath: "client_generated_id" });
        }
      };
      req.onsuccess = function (ev) { resolve(ev.target.result); };
      req.onerror = function (ev) { reject(ev.target.error); };
    });
  }

  function getAllPending() {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(STORE_NAME, "readonly");
        var store = tx.objectStore(STORE_NAME);
        var req = store.getAll();
        req.onsuccess = function () { resolve(req.result || []); };
        req.onerror = function () { reject(req.error); };
      });
    });
  }

  function saveOfflineRecord(rec) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(STORE_NAME, "readwrite");
        tx.objectStore(STORE_NAME).put(rec);
        tx.oncomplete = function () { resolve(rec); };
        tx.onerror = function () { reject(tx.error); };
      });
    });
  }

  function clearSyncedRecords(ids) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(STORE_NAME, "readwrite");
        var store = tx.objectStore(STORE_NAME);
        ids.forEach(function (id) { store.delete(id); });
        tx.oncomplete = function () { resolve(); };
        tx.onerror = function () { reject(tx.error); };
      });
    });
  }

  function getCsrfToken() {
    var input = document.querySelector("input[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  function renderLocalQueue() {
    var listEl = document.getElementById("idb-pending-list");
    var countBadge = document.getElementById("idb-pending-count");
    if (!listEl && !countBadge) return;
    getAllPending().then(function (items) {
      if (countBadge) countBadge.textContent = String(items.length);
      if (!listEl) return;
      if (!items.length) {
        listEl.innerHTML = '<tr><td colspan="5">No pending offline records in browser IndexedDB.</td></tr>';
        return;
      }
      listEl.innerHTML = items.map(function (r) {
        return '<tr><td><code>' + r.client_generated_id + '</code></td><td>' + r.metric + '</td><td>' + r.value + ' ' + r.unit + '</td><td>' + r.observed_at + '</td><td><span class="badge badge-warn">Local IndexedDB (Pending)</span></td></tr>';
      }).join("");
    }).catch(function () {});
  }

  document.addEventListener("DOMContentLoaded", function () {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    }

    var netPill = document.getElementById("network-status-pill");
    function updateOnlineStatus() {
      if (!netPill) return;
      if (navigator.onLine) {
        netPill.textContent = "Link: Online";
        netPill.className = "pill-link";
      } else {
        netPill.textContent = "Link: Offline (Local Cache)";
        netPill.className = "pill-link pill-alert";
      }
    }
    window.addEventListener("online", updateOnlineStatus);
    window.addEventListener("offline", updateOnlineStatus);
    updateOnlineStatus();
    renderLocalQueue();

    var offlineForm = document.getElementById("idb-offline-form");
    if (offlineForm) {
      offlineForm.addEventListener("submit", function (e) {
        e.preventDefault();
        var metric = document.getElementById("idb-metric").value;
        var val = parseFloat(document.getElementById("idb-value").value);
        var unit = document.getElementById("idb-unit").value || "°C";
        var stationId = document.getElementById("idb-station").value;
        var cid = "IDB-" + Date.now() + "-" + Math.random().toString(16).slice(2, 6).toUpperCase();
        saveOfflineRecord({
          client_generated_id: cid,
          station_id: stationId,
          metric: metric,
          value: val,
          unit: unit,
          observed_at: new Date().toISOString()
        }).then(function () {
          renderLocalQueue();
          offlineForm.reset();
        });
      });
    }

    var syncBtn = document.getElementById("idb-sync-btn");
    if (syncBtn) {
      syncBtn.addEventListener("click", function () {
        getAllPending().then(function (items) {
          if (!items.length) return;
          fetch("/telemetry/api/sync/", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": getCsrfToken()
            },
            body: JSON.stringify({ records: items })
          })
          .then(function (resp) { return resp.json(); })
          .then(function (data) {
            var doneIds = (data.synced || []).concat(data.deduplicated || []);
            return clearSyncedRecords(doneIds).then(function () {
              window.location.reload();
            });
          });
        });
      });
    }
  });
})();
