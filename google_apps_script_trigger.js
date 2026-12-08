/**
 * Google Apps Script (script.google.com) - Free 24/7 Cloud Trigger for JayLab Autopilot
 * Triggers GitHub Actions workflow_dispatch reliably at exact times (even when PC is off).
 *
 * Setup:
 * 1. Create a Fine-grained GitHub Personal Access Token (PAT) at:
 *    https://github.com/settings/personal-access-tokens/new
 *    - Repository access: Only select repositories -> dpharawech-cyber/jaylab-autopilot
 *    - Permissions -> Repository permissions -> Actions: Read and write
 * 2. Open https://script.google.com -> New project -> paste this code.
 * 3. Put your PAT in Project Settings -> Script Properties -> Key: GITHUB_TOKEN
 * 4. Run setupTriggers() once (and grant permission) to schedule 11:30 & 19:30 ICT daily!
 */

const GITHUB_OWNER = "dpharawech-cyber";
const GITHUB_REPO = "jaylab-autopilot";
const WORKFLOW_FILE = "jaylab_autopilot.yml";

function triggerJayLabAutopilot() {
  const token = PropertiesService.getScriptProperties().getProperty("GITHUB_TOKEN");
  if (!token) {
    throw new Error("Missing GITHUB_TOKEN in Script Properties.");
  }

  const url = `https://api.github.com/repos/${GITHUB_OWNER}/${GITHUB_REPO}/actions/workflows/${WORKFLOW_FILE}/dispatches`;
  const resp = UrlFetchApp.fetch(url, {
    method: "post",
    contentType: "application/json",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    payload: JSON.stringify({
      ref: "main",
      inputs: { dry_run: "false" },
    }),
    muteHttpExceptions: true,
  });

  const code = resp.getResponseCode();
  Logger.log(`GitHub dispatch HTTP ${code}: ${resp.getContentText()}`);
  if (code < 200 || code >= 300) {
    throw new Error(`Dispatch failed (${code}): ${resp.getContentText()}`);
  }
}

function setupTriggers() {
  // Remove old triggers for this function to avoid duplicates
  for (const t of ScriptApp.getProjectTriggers()) {
    if (t.getHandlerFunction() === "triggerJayLabAutopilot") {
      ScriptApp.deleteTrigger(t);
    }
  }
  // 11:30 ICT daily
  ScriptApp.newTrigger("triggerJayLabAutopilot")
    .timeBased()
    .everyDays(1)
    .atHour(11)
    .nearMinute(30)
    .inTimezone("Asia/Bangkok")
    .create();

  // 19:30 ICT daily
  ScriptApp.newTrigger("triggerJayLabAutopilot")
    .timeBased()
    .everyDays(1)
    .atHour(19)
    .nearMinute(30)
    .inTimezone("Asia/Bangkok")
    .create();

  Logger.log("Scheduled JayLab Autopilot triggers at ~11:30 and ~19:30 Asia/Bangkok!");
}
