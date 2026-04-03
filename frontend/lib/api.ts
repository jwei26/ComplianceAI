const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api";

export interface PolicyStatus {
  total_policies: number;
  total_provisions: number;
  status: string;
}

export interface PolicyInfo {
  policy_code: string;
  title: string;
  folder: string;
  topics: string[];
  num_provisions: number;
}

export interface Evidence {
  policy_code: string;
  excerpt: string;
  section: string | null;
  page: number | null;
}

export interface RequirementResult {
  requirement: {
    id: string;
    text: string;
    reference: string | null;
    page: number | null;
  };
  status: "met" | "partial" | "not_met";
  confidence: string;
  evidence: Evidence[];
  reasoning: string;
}

export interface JobStatus {
  job_id: string;
  status: "pending" | "extracting" | "checking" | "completed" | "failed";
  doc_type: string | null;
  filename: string;
  progress: number;
  total_requirements: number;
  completed_requirements: number;
  extracting_progress: number;
  extracting_total: number;
  results: RequirementResult[];
  error: string | null;
}

// ---- Knowledge Base ----

export async function getPoliciesStatus(): Promise<PolicyStatus> {
  const res = await fetch(`${API_BASE}/policies/status`);
  return res.json();
}

export async function getPolicies(): Promise<{ policies: PolicyInfo[]; total: number }> {
  const res = await fetch(`${API_BASE}/policies`);
  return res.json();
}

export async function uploadPolicy(file: File, folder = "uploaded") {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("folder", folder);
  const res = await fetch(`${API_BASE}/policies/upload`, {
    method: "POST",
    body: formData,
  });
  return res.json();
}

export async function uploadPoliciesBatch(files: File[], folder = "uploaded") {
  const formData = new FormData();
  files.forEach((f) => formData.append("files", f));
  formData.append("folder", folder);
  const res = await fetch(`${API_BASE}/policies/upload-batch`, {
    method: "POST",
    body: formData,
  });
  return res.json();
}

export async function getBatchProgress(): Promise<{
  running: boolean;
  completed: number;
  total: number;
  current_file: string;
}> {
  const res = await fetch(`${API_BASE}/policies/batch-progress`);
  return res.json();
}

export async function clearKnowledgeBase() {
  const res = await fetch(`${API_BASE}/policies`, { method: "DELETE" });
  return res.json();
}

export async function deletePolicy(policyCode: string) {
  const res = await fetch(`${API_BASE}/policies/${policyCode}`, { method: "DELETE" });
  return res.json();
}

// ---- Compliance Check ----

export async function uploadRegDoc(file: File): Promise<{ job_id: string; status: string; message: string }> {
  const formData = new FormData();
  formData.append("file", file);
  const res = await fetch(`${API_BASE}/upload`, {
    method: "POST",
    body: formData,
  });
  return res.json();
}

export async function getJobStatus(jobId: string): Promise<JobStatus> {
  const res = await fetch(`${API_BASE}/jobs/${jobId}`);
  return res.json();
}

// ---- Indexing ----

export async function startFullIndex() {
  const res = await fetch(`${API_BASE}/index`, { method: "POST" });
  return res.json();
}

export async function getIndexStatus() {
  const res = await fetch(`${API_BASE}/index/status`);
  return res.json();
}
