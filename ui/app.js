const MAX_BATCH_SIZE = 500;
const fileInput = document.querySelector("#record-file");
const fileLabel = document.querySelector("#file-label");
const processButton = document.querySelector("#process-button");
const preview = document.querySelector("#preview");
const message = document.querySelector("#message");
const rows = document.querySelector("#record-rows");
let pendingRecords = [];

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[char]);
}

function parseUpload(text, filename) {
  if (filename.toLowerCase().endsWith(".jsonl") || !filename.toLowerCase().endsWith(".json")) {
    const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    try {
      return lines.map((line) => JSON.parse(line));
    } catch {
      throw new Error("The JSONL file contains a line that is not valid JSON.");
    }
  }

  let data;
  try {
    data = JSON.parse(text);
  } catch {
    throw new Error("The selected file is not valid JSON.");
  }
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.records)) return data.records;
  return [data];
}

function showPreview() {
  if (!pendingRecords.length) {
    preview.hidden = true;
    processButton.disabled = true;
    return;
  }
  preview.hidden = false;
  preview.innerHTML = `<strong>${pendingRecords.length} record${pendingRecords.length === 1 ? "" : "s"} ready</strong><pre>${escapeHtml(JSON.stringify(pendingRecords.slice(0, 3), null, 2))}</pre>`;
  processButton.disabled = false;
}

async function refreshMetrics() {
  const response = await fetch("/api/v1/metrics");
  if (!response.ok) throw new Error("Could not load gateway metrics.");
  const data = await response.json();
  document.querySelector("#total-received").textContent = data.total_received;
  document.querySelector("#unique-records").textContent = data.unique_records;
  document.querySelector("#duplicate-records").textContent = data.duplicate_records;
  document.querySelector("#rejected-records").textContent = data.rejected_records;

  const [validResponse, rejectedResponse] = await Promise.all([
    fetch("/api/v1/records?validation_status=valid&limit=20"),
    fetch("/api/v1/records?validation_status=invalid&limit=20"),
  ]);
  if (!validResponse.ok || !rejectedResponse.ok) {
    throw new Error("Could not load recent records.");
  }
  const [validData, rejectedData] = await Promise.all([
    validResponse.json(),
    rejectedResponse.json(),
  ]);
  const recentRecords = [...validData.records, ...rejectedData.records]
    .sort((left, right) => Date.parse(right.processed_at) - Date.parse(left.processed_at))
    .slice(0, 20);
  if (!recentRecords.length) {
    rows.innerHTML = '<tr><td colspan="3" class="empty">No records processed yet.</td></tr>';
    return;
  }
  rows.innerHTML = recentRecords.map((record) => `
    <tr>
      <td><span class="status ${record.dedup_status.toLowerCase()}">${escapeHtml(record.dedup_status)}</span></td>
      <td>${escapeHtml(record.source_id || "—")}</td>
      <td class="url-cell" title="${escapeHtml(record.url || record.validation_errors?.join("; "))}">${escapeHtml(record.url || record.validation_errors?.join("; "))}</td>
    </tr>`).join("");
}

fileInput.addEventListener("change", async () => {
  const file = fileInput.files?.[0];
  if (!file) return;
  fileLabel.textContent = file.name;
  message.textContent = "";
  try {
    pendingRecords = parseUpload(await file.text(), file.name);
    showPreview();
  } catch (error) {
    pendingRecords = [];
    showPreview();
    message.textContent = error.message;
  }
});

document.querySelector("#refresh-button").addEventListener("click", async () => {
  try {
    await refreshMetrics();
    message.textContent = "Dashboard refreshed.";
  } catch (error) {
    message.textContent = error.message;
  }
});

processButton.addEventListener("click", async () => {
  processButton.disabled = true;
  message.textContent = "Processing records…";
  const allResults = [];
  try {
    for (let start = 0; start < pendingRecords.length; start += MAX_BATCH_SIZE) {
      const batch = pendingRecords.slice(start, start + MAX_BATCH_SIZE);
      const response = await fetch("/api/v1/records/process/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ records: batch }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "Batch processing failed.");
      allResults.push(...result.results);
    }

    const summary = {
      received: allResults.length,
      valid_records: allResults.filter((item) => item.validation_status === "valid").length,
      unique_records: allResults.filter((item) => item.dedup_status === "UNIQUE").length,
      duplicate_records: allResults.filter((item) => item.dedup_status === "DUPLICATE").length,
      rejected_records: allResults.filter((item) => item.validation_status === "invalid").length,
    };
    document.querySelector("#batch-summary").hidden = false;
    document.querySelector("#batch-summary").textContent =
      `${summary.received} received · ${summary.unique_records} unique · ${summary.duplicate_records} duplicates · ${summary.rejected_records} rejected`;
    rows.innerHTML = allResults.slice(-20).reverse().map((record) => `
      <tr>
        <td><span class="status ${record.dedup_status.toLowerCase()}">${escapeHtml(record.dedup_status)}</span></td>
        <td>${escapeHtml(record.source_id || "—")}</td>
        <td class="url-cell" title="${escapeHtml(record.url || record.validation_errors?.join("; "))}">${escapeHtml(record.url || record.validation_errors?.join("; "))}</td>
      </tr>`).join("");
    await refreshMetrics();
    pendingRecords = [];
    fileInput.value = "";
    fileLabel.textContent = "Choose a record file";
    showPreview();
    message.textContent = `${summary.received} records processed.`;
  } catch (error) {
    message.textContent = error.message;
    processButton.disabled = false;
  }
});

refreshMetrics().catch((error) => {
  message.textContent = error.message;
});
