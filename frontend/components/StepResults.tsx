"use client";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ResultsTable } from "./ResultsTable";
import type { JobStatus } from "@/lib/api";

interface Props {
  job: JobStatus;
  onNewCheck: () => void;
}

export function StepResults({ job, onNewCheck }: Props) {
  const results = job.results || [];
  const met = results.filter((r) => r.status === "met").length;
  const partial = results.filter((r) => r.status === "partial").length;
  const notMet = results.filter((r) => r.status === "not_met").length;
  const total = results.length;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="text-2xl">{"\uD83D\uDCC4"}</span>
          <div>
            <p className="font-semibold text-gray-900">{job.filename}</p>
            <p className="text-sm text-gray-400">
              {total} requirements analyzed
            </p>
          </div>
        </div>
        <Button variant="outline" onClick={onNewCheck}>
          {"\u2190"} New Check
        </Button>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-3 gap-4">
        <Card className="border-green-200 bg-green-50/50">
          <CardContent className="pt-6 text-center">
            <div className="text-4xl font-bold text-green-700">{met}</div>
            <div className="text-sm text-green-600 font-medium mt-1">Met</div>
            {total > 0 && (
              <div className="text-xs text-green-500 mt-0.5">
                {Math.round((met / total) * 100)}%
              </div>
            )}
          </CardContent>
        </Card>
        <Card className="border-yellow-200 bg-yellow-50/50">
          <CardContent className="pt-6 text-center">
            <div className="text-4xl font-bold text-yellow-700">{partial}</div>
            <div className="text-sm text-yellow-600 font-medium mt-1">Partial</div>
            {total > 0 && (
              <div className="text-xs text-yellow-500 mt-0.5">
                {Math.round((partial / total) * 100)}%
              </div>
            )}
          </CardContent>
        </Card>
        <Card className="border-red-200 bg-red-50/50">
          <CardContent className="pt-6 text-center">
            <div className="text-4xl font-bold text-red-700">{notMet}</div>
            <div className="text-sm text-red-600 font-medium mt-1">Not Met</div>
            {total > 0 && (
              <div className="text-xs text-red-500 mt-0.5">
                {Math.round((notMet / total) * 100)}%
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Color bar */}
      {total > 0 && (
        <div className="flex h-3 rounded-full overflow-hidden bg-gray-100">
          <div className="bg-green-500 transition-all" style={{ width: `${(met / total) * 100}%` }} />
          <div className="bg-yellow-500 transition-all" style={{ width: `${(partial / total) * 100}%` }} />
          <div className="bg-red-500 transition-all" style={{ width: `${(notMet / total) * 100}%` }} />
        </div>
      )}

      {/* Results Table */}
      {results.length > 0 && <ResultsTable results={results} />}
    </div>
  );
}
