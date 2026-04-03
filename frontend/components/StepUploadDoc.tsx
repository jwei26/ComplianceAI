"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Badge } from "@/components/ui/badge";
import { FileDropzone } from "./FileDropzone";
import { uploadRegDoc, getJobStatus, type JobStatus } from "@/lib/api";

interface Props {
  onComplete: (job: JobStatus) => void;
  onBack: () => void;
}

export function StepUploadDoc({ onComplete, onBack }: Props) {
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<JobStatus | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const startPolling = useCallback((id: string) => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = setInterval(async () => {
      try {
        const status = await getJobStatus(id);
        setJob(status);
        if (status.status === "completed") {
          if (pollRef.current) clearInterval(pollRef.current);
          pollRef.current = null;
          onComplete(status);
        } else if (status.status === "failed") {
          if (pollRef.current) clearInterval(pollRef.current);
          pollRef.current = null;
        }
      } catch { /* ignore */ }
    }, 1500);
  }, [onComplete]);

  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, []);

  const handleUpload = async (files: File[]) => {
    const file = files[0];
    if (!file) return;

    setError(null);
    setUploading(true);
    setJob(null);
    setJobId(null);

    try {
      const result = await uploadRegDoc(file);
      if (result.job_id) {
        setJobId(result.job_id);
        startPolling(result.job_id);
      } else {
        setError(result.message || "Upload failed");
      }
    } catch {
      setError("Failed to upload document");
    } finally {
      setUploading(false);
    }
  };

  const isProcessing = job && job.status !== "completed" && job.status !== "failed";

  // Progress calculation
  const extractingPercent = job && job.extracting_total > 0
    ? Math.round((job.extracting_progress / job.extracting_total) * 100)
    : 0;
  const checkingPercent = job && job.total_requirements > 0
    ? Math.round((job.completed_requirements / job.total_requirements) * 100)
    : 0;

  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      {/* Upload area — only show when not processing */}
      {!isProcessing && !job?.status && (
        <FileDropzone
          onFiles={handleUpload}
          icon={"\uD83D\uDCCB"}
          title="Drop a regulatory document here"
          subtitle="PDF format - submission review forms or policy guides"
          loading={uploading}
          loadingText="Uploading document..."
        />
      )}

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
          {error}
        </div>
      )}

      {/* Processing Progress */}
      {isProcessing && (
        <Card>
          <CardContent className="py-8">
            <div className="space-y-6">
              {/* File info */}
              <div className="flex items-center gap-3">
                <span className="text-2xl">{"\uD83D\uDCC4"}</span>
                <div>
                  <p className="font-semibold text-gray-900">{job.filename}</p>
                  {job.doc_type && (
                    <Badge variant="outline" className="mt-1">
                      {job.doc_type === "structured" ? "Structured Form" : "Narrative Document"}
                    </Badge>
                  )}
                </div>
              </div>

              {/* Extracting phase */}
              {job.status === "extracting" && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-sm">
                    <span className="font-medium text-blue-700">
                      Extracting requirements...
                    </span>
                    {job.extracting_total > 0 ? (
                      <span className="text-gray-500">
                        Section {job.extracting_progress}/{job.extracting_total}
                      </span>
                    ) : (
                      <span className="text-gray-400">Analyzing document structure</span>
                    )}
                  </div>
                  <Progress
                    value={job.extracting_total > 0 ? extractingPercent : 0}
                    className="h-2"
                  />
                  {job.extracting_total > 0 && (
                    <p className="text-xs text-gray-400 text-right">{extractingPercent}%</p>
                  )}
                </div>
              )}

              {/* Checking phase */}
              {job.status === "checking" && (
                <div className="space-y-2">
                  {/* Show extracting as done */}
                  <div className="flex items-center gap-2 text-sm text-green-600">
                    <span>{"\u2713"}</span>
                    <span>{job.total_requirements} requirements extracted</span>
                  </div>

                  <div className="flex items-center justify-between text-sm">
                    <span className="font-medium text-blue-700">
                      Checking compliance...
                    </span>
                    <span className="text-gray-500">
                      {job.completed_requirements}/{job.total_requirements}
                    </span>
                  </div>
                  <Progress value={checkingPercent} className="h-2" />
                  <p className="text-xs text-gray-400 text-right">{checkingPercent}%</p>

                  {/* Live count */}
                  {job.results && job.results.length > 0 && (
                    <div className="flex gap-4 text-xs text-gray-500 pt-1">
                      <span className="text-green-600">
                        {job.results.filter(r => r.status === "met").length} met
                      </span>
                      <span className="text-yellow-600">
                        {job.results.filter(r => r.status === "partial").length} partial
                      </span>
                      <span className="text-red-600">
                        {job.results.filter(r => r.status === "not_met").length} not met
                      </span>
                    </div>
                  )}
                </div>
              )}

              {/* Pending */}
              {job.status === "pending" && (
                <div className="flex items-center gap-2 text-sm text-gray-500">
                  <div className="animate-spin w-4 h-4 border-2 border-gray-300 border-t-blue-500 rounded-full" />
                  <span>Starting analysis...</span>
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Failed */}
      {job?.status === "failed" && (
        <div className="space-y-4">
          <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
            Analysis failed: {job.error || "Unknown error"}
          </div>
          <Button variant="outline" onClick={() => { setJob(null); setJobId(null); }}>
            Try Again
          </Button>
        </div>
      )}

      {/* Back button */}
      <div className="flex items-center justify-between pt-4">
        <Button variant="ghost" onClick={onBack}>
          {"\u2190"} Back to Knowledge Base
        </Button>
        <div />
      </div>
    </div>
  );
}
