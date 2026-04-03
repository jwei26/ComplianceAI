"use client";

import { useState, useCallback } from "react";
import { Stepper } from "@/components/Stepper";
import { StepKnowledgeBase } from "@/components/StepKnowledgeBase";
import { StepUploadDoc } from "@/components/StepUploadDoc";
import { StepResults } from "@/components/StepResults";
import type { JobStatus } from "@/lib/api";

const STEPS = [
  { label: "Knowledge Base", description: "Upload policies" },
  { label: "Requirements", description: "Upload regulatory doc" },
  { label: "Results", description: "View compliance" },
];

export default function Home() {
  const [activeStep, setActiveStep] = useState(0);
  const [completedSteps, setCompletedSteps] = useState<Set<number>>(new Set());
  const [hasKBData, setHasKBData] = useState(false);
  const [completedJob, setCompletedJob] = useState<JobStatus | null>(null);

  const markComplete = useCallback((step: number) => {
    setCompletedSteps((prev) => new Set([...prev, step]));
  }, []);

  const canNavigate = useCallback((step: number) => {
    if (step === 0) return true;
    if (step === 1) return hasKBData;
    if (step === 2) return completedJob !== null;
    return false;
  }, [hasKBData, completedJob]);

  const handleKBNext = () => {
    markComplete(0);
    setActiveStep(1);
  };

  const handleKBStatus = useCallback((has: boolean) => {
    setHasKBData(has);
    if (has) markComplete(0);
  }, [markComplete]);

  const handleCheckComplete = useCallback((job: JobStatus) => {
    setCompletedJob(job);
    markComplete(1);
    setActiveStep(2);
  }, [markComplete]);

  const handleNewCheck = () => {
    setCompletedJob(null);
    setCompletedSteps((prev) => {
      const next = new Set(prev);
      next.delete(1);
      next.delete(2);
      return next;
    });
    setActiveStep(1);
  };

  return (
    <div>
      <Stepper
        steps={STEPS}
        activeStep={activeStep}
        completedSteps={completedSteps}
        onStepClick={setActiveStep}
        canNavigate={canNavigate}
      />

      {activeStep === 0 && (
        <StepKnowledgeBase
          onNext={handleKBNext}
          onStatusChange={handleKBStatus}
        />
      )}

      {activeStep === 1 && (
        <StepUploadDoc
          onComplete={handleCheckComplete}
          onBack={() => setActiveStep(0)}
        />
      )}

      {activeStep === 2 && completedJob && (
        <StepResults
          job={completedJob}
          onNewCheck={handleNewCheck}
        />
      )}
    </div>
  );
}
