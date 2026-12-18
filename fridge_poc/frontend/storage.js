// One local setup per browser. IndexedDB also fits the original normalized photo.
let localDB;
function openStorage() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('fridge-scan', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('inventory');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function storageError() {
  byId('storage-warning').textContent = 'Local save unavailable. Keep this tab open to retain edits.';
  byId('save-status').textContent = 'Unsaved';
}

async function restoreSetup() {
  scanButton.disabled = true;
  try {
    localDB = await openStorage();
    const request = localDB.transaction('inventory').objectStore('inventory').get('current');
    request.onsuccess = () => {
      if (request.result) {
        const state = request.result;
        originalScan = state.scan;
        draft = state.draft.map(prefill);
        finished = state.finished;
        nextDraftId = state.nextId;
        inventoryRevision = state.inventoryRevision ?? null;
        sections.reset(state.drawings);
        displayScan();
        byId('save-status').textContent = 'Saved on this device';
      }
      checkSavedInventory();
      scanButton.disabled = false;
    };
    request.onerror = () => { storageError(); checkSavedInventory(); scanButton.disabled = false; };
  } catch {
    scanButton.disabled = false;
    checkSavedInventory();
    storageError();
  }
}

function saveSetup(onSaved) {
  try {
    const tx = localDB.transaction('inventory', 'readwrite');
    byId('save-status').textContent = 'Saving…';
    tx.oncomplete = () => {
      byId('storage-warning').textContent = '';
      byId('save-status').textContent = 'Saved on this device';
      onSaved?.();
    };
    tx.onabort = storageError;
    tx.objectStore('inventory').put({
      scan: originalScan, draft, finished, nextId: nextDraftId, drawings: sections.drawings(), inventoryRevision,
    }, 'current');
  } catch {
    storageError();
  }
}

byId('clear-setup').onclick = () => {
  if (!localDB || !confirm('Clear the photo and draft from this browser? Your saved database inventory will remain.')) return;
  const tx = localDB.transaction('inventory', 'readwrite');
  tx.oncomplete = () => location.reload();
  tx.onabort = storageError;
  tx.objectStore('inventory').clear();
};
