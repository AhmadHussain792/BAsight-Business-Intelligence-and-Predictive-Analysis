import { ApiError, ChatResponse, DatasetResponse, InsightsResponse, SchemaResponse } from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "https://basight.vercel.app/";

// `detail` is normally a string, but FastAPI validation errors send an array of objects;
// rendering that directly would crash React, so anything non-string becomes readable text
function detailToMessage(detail: unknown): string | null {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((d) => (typeof d === "string" ? d : typeof d?.msg === "string" ? d.msg : null))
      .filter((m): m is string => !!m);
    if (parts.length) return parts.join("; ");
  }
  return null;
}

async function handleResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}.`;
    let code: string | null = null;
    try {
      const body = await response.json();
      detail = detailToMessage(body?.detail) ?? detail;
      if (typeof body?.error_code === "string") code = body.error_code;
    } catch {
      // response wasnt JSON: fall back to the generic message above
    }
    throw new ApiError(detail, response.status, code);
  }
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError("The server sent a response that could not be read.", response.status);
  }
}

export async function uploadDataset(file: File): Promise<DatasetResponse> {
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch(`${API_BASE}/api/datasets`, {
    method: "POST",
    body: formData,
  });
  return handleResponse<DatasetResponse>(response);
}

export async function getDataset(datasetId: string): Promise<DatasetResponse> {
  const response = await fetch(`${API_BASE}/api/datasets/${datasetId}`);
  return handleResponse<DatasetResponse>(response);
}

export async function getSchema(datasetId: string): Promise<SchemaResponse> {
  const response = await fetch(`${API_BASE}/api/datasets/${datasetId}/schema`);
  return handleResponse<SchemaResponse>(response);
}

export async function getInsights(datasetId: string): Promise<InsightsResponse> {
  const response = await fetch(`${API_BASE}/api/datasets/${datasetId}/insights`);
  return handleResponse<InsightsResponse>(response);
}

export async function deleteDataset(datasetId: string): Promise<void> {
  const response = await fetch(`${API_BASE}/api/datasets/${datasetId}`, { method: "DELETE" });
  await handleResponse(response);
}

export async function sendChatMessage(datasetId: string, message: string): Promise<ChatResponse> {
  const response = await fetch(`${API_BASE}/api/datasets/${datasetId}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  });
  return handleResponse<ChatResponse>(response);
}

export async function resetChat(datasetId: string): Promise<void> {
  const response = await fetch(`${API_BASE}/api/datasets/${datasetId}/chat`, { method: "DELETE" });
  await handleResponse(response);
}
