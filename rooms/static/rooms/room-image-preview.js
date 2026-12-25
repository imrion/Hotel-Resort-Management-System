function initializeRoomImagePreview() {
  const input = document.getElementById("id_image") || document.getElementById("image");
  if (!input || input.type !== "file") return;

  const preview = document.createElement("img");
  preview.alt = "Selected room image preview";
  preview.style.cssText = "display:none; max-width:240px; max-height:160px; margin-top:12px;";
  input.insertAdjacentElement("afterend", preview);
  let objectUrl;
  input.addEventListener("change", () => {
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = undefined;
    const file = input.files[0];
    if (!file || !file.type.startsWith("image/")) {
      preview.removeAttribute("src");
      preview.style.display = "none";
      return;
    }
    objectUrl = URL.createObjectURL(file);
    preview.src = objectUrl;
    preview.style.display = "block";
  });
  window.addEventListener("pagehide", () => {
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initializeRoomImagePreview);
} else {
  initializeRoomImagePreview();
}
