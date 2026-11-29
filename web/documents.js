/* Document photo: kind picker, downscale, then a document message on the socket. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let docEpoch = 0;

  function handleCameraClick() {
    openPicker(null);
  }

  function openPicker(preset) {
    state.docPreset = null;
    if (!state.config.sarvam) {
      U.showToast("Sarvam key not set: document photo reading is unavailable / Sarvam कुंजी सेट नहीं है");
      return;
    }
    state.docPreset = preset;
    el.fileCamera.value = "";
    el.fileCamera.click();
  }

  // From the IFSC buttons: the kind is already known, so the photo goes without the kind picker.
  function pickFor(kind) {
    openPicker(kind);
  }

  function handleFileSelected(e) {
    const file = e.target.files && e.target.files[0];
    const preset = state.docPreset;
    state.docPreset = null;
    if (!file) return;
    state.pendingDocFile = file;
    if (preset) {
      submitDocument(preset);
      return;
    }
    el.docFileName.textContent = file.name || "Selected photo";
    el.docSheet.hidden = false;
  }

  function closeDocSheet() {
    el.docSheet.hidden = true;
    state.pendingDocFile = null;
    el.fileCamera.value = "";
  }

  function cancelPending() {
    docEpoch += 1;
    state.docPreset = null;
    closeDocSheet();
  }

  async function submitDocument(kind) {
    const file = state.pendingDocFile;
    closeDocSheet();
    if (!file) return;

    const epoch = docEpoch;
    try {
      const { b64, mime } = await prepareImagePayload(file);
      if (epoch !== docEpoch) return;
      if (!U.ws.send({ type: "document", kind, b64, mime, id: U.ws.nextId() })) return;
      U.messages.appendSystemNote(`Sent ${kind.toUpperCase()} photo for reading / फ़ोटो भेजी गई`);
    } catch (_) {
      if (epoch !== docEpoch) return;
      U.showToast("Failed to read photo / फ़ोटो पढ़ने में समस्या हुई");
    }
  }

  async function prepareImagePayload(file) {
    const defaultMime = file.type || "image/jpeg";
    if (file.size <= 1400000) {
      const b64 = await U.blobToBase64(file);
      return { b64, mime: defaultMime };
    }

    // Downscale large camera photos so WS payload stays fast and within limits
    try {
      const img = await loadImageFromFile(file);
      const maxDim = 1600;
      const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
      const w = Math.max(1, Math.round(img.width * scale));
      const h = Math.max(1, Math.round(img.height * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, w, h);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
      if (blob) {
        const b64 = await U.blobToBase64(blob);
        return { b64, mime: "image/jpeg" };
      }
    } catch (_) {
      // Fallback to raw file
    }

    const b64 = await U.blobToBase64(file);
    return { b64, mime: defaultMime };
  }

  function loadImageFromFile(file) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        URL.revokeObjectURL(url);
        resolve(img);
      };
      img.onerror = (err) => {
        URL.revokeObjectURL(url);
        reject(err);
      };
      img.src = url;
    });
  }

  U.docs = { handleCameraClick, handleFileSelected, closeDocSheet, cancelPending, submitDocument, pickFor };
})();
