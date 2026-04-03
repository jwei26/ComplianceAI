"use client";

import { useState } from "react";
import { Card } from "@/components/ui/card";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { StatusBadge, ConfidenceBadge } from "./StatusBadge";
import type { RequirementResult } from "@/lib/api";

const STATUS_BORDER = {
  met: "border-l-green-500",
  partial: "border-l-yellow-500",
  not_met: "border-l-red-500",
};

function EvidenceCard({ evidence, status }: { evidence: RequirementResult["evidence"][0]; status: string }) {
  return (
    <div className={`bg-gray-50 border border-l-4 ${STATUS_BORDER[status as keyof typeof STATUS_BORDER] || ""} rounded-md p-3`}>
      <div className="flex items-center gap-2 mb-1">
        <span className="font-mono text-xs font-semibold text-blue-700">
          {evidence.policy_code}
        </span>
        {evidence.section && (
          <span className="text-xs text-gray-400">{evidence.section}</span>
        )}
        {evidence.page && (
          <span className="text-xs text-gray-400">Page {evidence.page}</span>
        )}
      </div>
      <p className="text-sm text-gray-700 italic leading-relaxed">
        &ldquo;{evidence.excerpt}&rdquo;
      </p>
    </div>
  );
}

function ResultRow({ result }: { result: RequirementResult }) {
  const [expanded, setExpanded] = useState(false);
  const req = result.requirement;

  return (
    <>
      <TableRow
        className="cursor-pointer hover:bg-gray-50 transition-colors"
        onClick={() => setExpanded(!expanded)}
      >
        <TableCell className="font-mono text-xs w-[70px]">{req.id}</TableCell>
        <TableCell className="w-[90px]">
          <StatusBadge status={result.status} />
        </TableCell>
        <TableCell>
          <p className="text-sm text-gray-700 line-clamp-2">{req.text}</p>
        </TableCell>
        <TableCell className="w-[40px] text-gray-400 text-xs">
          {expanded ? "\u25BC" : "\u25B6"}
        </TableCell>
      </TableRow>
      {expanded && (
        <TableRow>
          <TableCell colSpan={4} className={`border-l-4 ${STATUS_BORDER[result.status]} bg-white`}>
            <div className="p-5 space-y-4">
              <div>
                <div className="text-xs font-medium text-gray-400 uppercase tracking-wide mb-1">Requirement</div>
                <p className="text-sm text-gray-800 leading-relaxed">{req.text}</p>
                {req.reference && (
                  <p className="text-xs text-gray-400 mt-1">Reference: {req.reference}</p>
                )}
              </div>

              <div className="flex items-center gap-3">
                <StatusBadge status={result.status} />
                <ConfidenceBadge confidence={result.confidence} />
              </div>

              <div>
                <div className="text-xs font-medium text-gray-400 uppercase tracking-wide mb-1">Analysis</div>
                <p className="text-sm text-gray-700 leading-relaxed">{result.reasoning}</p>
              </div>

              {result.evidence && result.evidence.length > 0 && (
                <div>
                  <div className="text-xs font-medium text-gray-400 uppercase tracking-wide mb-2">
                    Evidence ({result.evidence.length})
                  </div>
                  <div className="space-y-2">
                    {result.evidence.map((e, i) => (
                      <EvidenceCard key={i} evidence={e} status={result.status} />
                    ))}
                  </div>
                </div>
              )}
            </div>
          </TableCell>
        </TableRow>
      )}
    </>
  );
}

type Filter = "all" | "met" | "partial" | "not_met";

export function ResultsTable({ results }: { results: RequirementResult[] }) {
  const [filter, setFilter] = useState<Filter>("all");

  const filtered = filter === "all" ? results : results.filter((r) => r.status === filter);
  const sorted = [...filtered].sort((a, b) => {
    const numA = parseInt(a.requirement.id.replace("REQ-", ""));
    const numB = parseInt(b.requirement.id.replace("REQ-", ""));
    return numA - numB;
  });

  return (
    <div className="space-y-4">
      <div className="flex gap-2">
        {(["all", "met", "partial", "not_met"] as Filter[]).map((f) => (
          <Button
            key={f}
            variant={filter === f ? "default" : "outline"}
            size="sm"
            onClick={() => setFilter(f)}
          >
            {f === "all" ? "All" : f === "met" ? "Met" : f === "partial" ? "Partial" : "Not Met"}
            {f !== "all" && (
              <span className="ml-1 opacity-60">
                ({results.filter((r) => r.status === f).length})
              </span>
            )}
          </Button>
        ))}
      </div>

      <Card>
        <div className="max-h-[600px] overflow-y-auto">
          <Table>
            <TableHeader className="sticky top-0 bg-white z-10">
              <TableRow>
                <TableHead className="w-[70px]">#</TableHead>
                <TableHead className="w-[90px]">Status</TableHead>
                <TableHead>Requirement</TableHead>
                <TableHead className="w-[40px]" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {sorted.map((result) => (
                <ResultRow key={result.requirement.id} result={result} />
              ))}
            </TableBody>
          </Table>
        </div>
      </Card>
    </div>
  );
}
