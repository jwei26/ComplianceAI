"use client";

interface Step {
  label: string;
  description: string;
}

interface StepperProps {
  steps: Step[];
  activeStep: number;
  completedSteps: Set<number>;
  onStepClick: (step: number) => void;
  canNavigate: (step: number) => boolean;
}

export function Stepper({ steps, activeStep, completedSteps, onStepClick, canNavigate }: StepperProps) {
  return (
    <div className="flex items-center justify-center gap-0 mb-8">
      {steps.map((step, idx) => {
        const isActive = idx === activeStep;
        const isCompleted = completedSteps.has(idx);
        const isClickable = canNavigate(idx);

        return (
          <div key={idx} className="flex items-center">
            {/* Step */}
            <button
              onClick={() => isClickable && onStepClick(idx)}
              disabled={!isClickable}
              className={`flex items-center gap-3 px-5 py-3 rounded-lg transition-all ${
                isActive
                  ? "bg-blue-50 border-2 border-blue-500"
                  : isCompleted
                  ? "bg-green-50 border-2 border-green-300 hover:bg-green-100"
                  : isClickable
                  ? "bg-gray-50 border-2 border-gray-200 hover:bg-gray-100"
                  : "bg-gray-50 border-2 border-gray-100 opacity-50 cursor-not-allowed"
              }`}
            >
              {/* Number / Check */}
              <div
                className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold ${
                  isActive
                    ? "bg-blue-500 text-white"
                    : isCompleted
                    ? "bg-green-500 text-white"
                    : "bg-gray-200 text-gray-500"
                }`}
              >
                {isCompleted ? "\u2713" : idx + 1}
              </div>

              {/* Label */}
              <div className="text-left">
                <div className={`text-sm font-semibold ${
                  isActive ? "text-blue-700" : isCompleted ? "text-green-700" : "text-gray-500"
                }`}>
                  {step.label}
                </div>
                <div className="text-xs text-gray-400">{step.description}</div>
              </div>
            </button>

            {/* Connector line */}
            {idx < steps.length - 1 && (
              <div className={`w-12 h-0.5 mx-1 ${
                completedSteps.has(idx) ? "bg-green-300" : "bg-gray-200"
              }`} />
            )}
          </div>
        );
      })}
    </div>
  );
}
