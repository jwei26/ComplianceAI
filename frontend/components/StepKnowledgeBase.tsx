"use client";

import { useEffect, useState, useCallback, useRef } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { FileDropzone } from "./FileDropzone";
import {
  getPoliciesStatus, getPolicies, uploadPoliciesBatch, getBatchProgress,
  clearKnowledgeBase, type PolicyInfo, type PolicyStatus,
} from "@/lib/api";

type Phase = "idle" | "uploading" | "indexing" | "done";

interface Props {
  onNext: () => void;
  onStatusChange: (hasData: boolean) => void;
}

export function StepKnowledgeBase({ onNext, onStatusChange }: Props) {
  const [status, setStatus] = useState<PolicyStatus | null>(null);
  const [policies, setPolicies] = useState<PolicyInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [showList, setShowList] = useState(false);

  // Upload/indexing state
  const [phase, setPhase] = useState<Phase>("idle");
  const [uploadedFiles, setUploadedFiles] = useState<string[]>([]);
  const [indexedCount, setIndexedCount] = useState(0);
  const [targetCount, setTargetCount] = useState(0);
  const [doneMessage, setDoneMessage] = useState<string>("");
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [s, p] = await Promise.all([getPoliciesStatus(), getPolicies()]);
      setStatus(s);
      setPolicies(p.policies);
      onStatusChange(s.total_policies > 0);
    } catch {
      console.error("Failed to fetch policies");
    } finally {
      setLoading(false);
    }
  }, [onStatusChange]);

  useEffect(() => {
    refresh();
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [refresh]);

  const handleFiles = async (files: File[]) => {
    const pdfFiles = files.filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    if (pdfFiles.length === 0) return;

    // Phase 1: Uploading
    setPhase("uploading");
    setUploadedFiles(pdfFiles.map((f) => f.name));
    setTargetCount(pdfFiles.length);
    setIndexedCount(0);

    try {
      await uploadPoliciesBatch(pdfFiles);

      // Phase 2: Indexing — track progress via backend batch-progress endpoint
      setPhase("indexing");

      if (pollRef.current) clearInterval(pollRef.current);

      pollRef.current = setInterval(async () => {
        try {
          const bp = await getBatchProgress();
          setIndexedCount(bp.completed);
          setTargetCount(bp.total);

          if (!bp.running && bp.completed > 0) {
            if (pollRef.current) clearInterval(pollRef.current);
            pollRef.current = null;
            // Final refresh
            const finalStatus = await getPoliciesStatus();
            setStatus(finalStatus);
            const p = await getPolicies();
            setPolicies(p.policies);
            onStatusChange(finalStatus.total_policies > 0);
            setDoneMessage(`Indexing complete. ${finalStatus.total_policies} policies, ${finalStatus.total_provisions} provisions in knowledge base.`);
            setPhase("done");
          }
        } catch {
          // ignore polling errors
        }
      }, 1000);

      // Safety timeout: 10 minutes
      setTimeout(() => {
        if (pollRef.current) {
          clearInterval(pollRef.current);
          pollRef.current = null;
          refresh();
          setPhase("done");
          setDoneMessage("Indexing timed out. Check knowledge base status.");
        }
      }, 600000);
    } catch {
      setPhase("idle");
      alert("Upload failed. Please try again.");
    }
  };

  const handleClear = async () => {
    if (!confirm("Clear the entire knowledge base? This cannot be undone.")) return;
    await clearKnowledgeBase();
    setPhase("idle");
    setUploadedFiles([]);
    refresh();
  };

  const handleNewUpload = () => {
    setPhase("idle");
    setUploadedFiles([]);
  };

  const hasData = (status?.total_policies ?? 0) > 0;
  const isBusy = phase === "uploading" || phase === "indexing";
  const indexPercent = targetCount > 0 ? Math.round((indexedCount / targetCount) * 100) : 0;

  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      {/* Status Cards */}
      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-gray-400">Policies Indexed</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-4xl font-bold text-gray-900">
              {loading ? "..." : status?.total_policies?.toLocaleString() ?? 0}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-gray-400">Provisions Extracted</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-4xl font-bold text-gray-900">
              {loading ? "..." : status?.total_provisions?.toLocaleString() ?? 0}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Upload area — only when idle or done */}
      {(phase === "idle" || phase === "done") && (
        <>
          {phase === "done" && (
            <div className="bg-green-50 border border-green-200 text-green-700 px-4 py-3 rounded-lg text-sm flex items-center justify-between">
              <span>{doneMessage}</span>
              <Button variant="ghost" size="sm" onClick={handleNewUpload} className="text-green-700">
                Upload More
              </Button>
            </div>
          )}

          {phase === "idle" && (
            <FileDropzone
              onFiles={handleFiles}
              multiple
              icon={"\uD83D\uDCDA"}
              title="Drop policy PDFs here"
              subtitle="Upload one or more policy documents to build the knowledge base"
            />
          )}
        </>
      )}

      {/* Uploading phase */}
      {phase === "uploading" && (
        <Card>
          <CardContent className="py-6">
            <div className="space-y-4">
              <div className="flex items-center gap-3">
                <div className="animate-spin w-5 h-5 border-2 border-blue-300 border-t-blue-600 rounded-full" />
                <span className="font-medium text-gray-700">
                  Uploading {uploadedFiles.length} file(s)...
                </span>
              </div>
              <div className="text-sm text-gray-500 max-h-32 overflow-y-auto space-y-1">
                {uploadedFiles.map((name, i) => (
                  <div key={i} className="flex items-center gap-2">
                    <span className="text-gray-400">{"\uD83D\uDCC4"}</span>
                    <span className="truncate">{name}</span>
                  </div>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Indexing phase */}
      {phase === "indexing" && (
        <Card>
          <CardContent className="py-6">
            <div className="space-y-4">
              {/* File list with received confirmation */}
              <div className="flex items-center gap-2 text-sm text-green-600">
                <span>{"\u2713"}</span>
                <span>{uploadedFiles.length} file(s) received</span>
              </div>

              {/* Progress */}
              <div className="space-y-2">
                <div className="flex items-center justify-between text-sm">
                  <span className="font-medium text-blue-700">
                    Indexing policies...
                  </span>
                  <span className="text-gray-500">
                    {indexedCount} / {targetCount} files
                  </span>
                </div>
                <Progress value={indexPercent} className="h-2" />
                <p className="text-xs text-gray-400 text-right">{indexPercent}%</p>
              </div>

              {/* Live counts */}
              <div className="text-xs text-gray-500">
                {status?.total_policies ?? 0} policies, {status?.total_provisions ?? 0} provisions in knowledge base
              </div>

              {/* File list */}
              <div className="text-sm text-gray-500 max-h-40 overflow-y-auto space-y-1 border-t pt-3">
                {uploadedFiles.map((name, i) => {
                  const isDone = i < indexedCount;
                  return (
                    <div key={i} className="flex items-center gap-2">
                      <span className={isDone ? "text-green-500" : "text-gray-300"}>
                        {isDone ? "\u2713" : "\u25CB"}
                      </span>
                      <span className={isDone ? "text-gray-700" : "text-gray-400"}>{name}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Expandable policy list */}
      {hasData && !isBusy && (
        <div>
          <button
            onClick={() => setShowList(!showList)}
            className="text-sm text-gray-500 hover:text-gray-700 flex items-center gap-1"
          >
            {showList ? "\u25BC" : "\u25B6"} View indexed policies ({policies.length})
          </button>

          {showList && (
            <Card className="mt-3">
              <div className="max-h-64 overflow-y-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Code</TableHead>
                      <TableHead>Title</TableHead>
                      <TableHead className="text-right">Provisions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {policies.map((p) => (
                      <TableRow key={p.policy_code}>
                        <TableCell className="font-mono text-xs">{p.policy_code}</TableCell>
                        <TableCell className="text-sm truncate max-w-[250px]">{p.title}</TableCell>
                        <TableCell className="text-right text-sm">{p.num_provisions}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </Card>
          )}
        </div>
      )}

      {/* Actions */}
      <div className="flex items-center justify-between pt-4">
        {hasData && !isBusy ? (
          <Button variant="outline" size="sm" className="text-red-500 hover:text-red-700" onClick={handleClear}>
            Clear Knowledge Base
          </Button>
        ) : (
          <div />
        )}

        <Button onClick={onNext} disabled={!hasData || isBusy} size="lg">
          {isBusy ? "Indexing in progress..." : hasData ? "Next: Upload Requirements \u2192" : "Upload policies to continue"}
        </Button>
      </div>
    </div>
  );
}
