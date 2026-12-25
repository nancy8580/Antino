// Shows how many days a leave request will use, or what is wrong with it,
// before it is sent. The server checks everything again when the form is
// submitted, so this is only a convenience.

const applyForm = document.getElementById("apply-form");
const previewText = document.getElementById("leave-preview");

async function updatePreview() {
  const fields = new FormData(applyForm);
  if (!fields.get("start_date") || !fields.get("end_date")) {
    previewText.textContent = "";
    return;
  }
  const query = new URLSearchParams({
    leave_type: fields.get("leave_type"),
    start_date: fields.get("start_date"),
    end_date: fields.get("end_date"),
  });
  try {
    const response = await fetch("/leave/preview?" + query);
    const result = await response.json();
    previewText.textContent = result.message;
    previewText.className = result.ok ? "preview preview-ok" : "preview preview-problem";
  } catch (error) {
    previewText.textContent = "";  // no preview; the server still checks on submit
  }
}

applyForm.addEventListener("change", updatePreview);
updatePreview();  // also show it when the page reopens with typed values after an error
