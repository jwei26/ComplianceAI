"use client";

import { useState, useRef } from "react";

interface FileDropzoneProps {
  onFiles: (files: File[]) => void;
  multiple?: boolean;
  accept?: string;
  icon?: string;
  title: string;
  subtitle: string;
  loading?: boolean;
  loadingText?: string;
}

export function FileDropzone({
  onFiles,
  multiple = false,
  accept = ".pdf",
  icon = "\uD83D\uDCC4",
  title,
  subtitle,
  loading = false,
  loadingText = "Processing...",
}: FileDropzoneProps) {
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const files = Array.from(e.dataTransfer.files).filter((f) =>
      f.name.toLowerCase().endsWith(".pdf")
    );
    if (files.length > 0) onFiles(files);
  };

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
      onDragLeave={() => setDragOver(false)}
      onDrop={handleDrop}
      onClick={() => inputRef.current?.click()}
      className={`
        border-2 border-dashed rounded-xl p-10 text-center transition-all cursor-pointer
        ${dragOver
          ? "border-blue-500 bg-blue-50 scale-[1.01]"
          : "border-gray-200 hover:border-blue-300 hover:bg-blue-50/30"
        }
      `}
    >
      <input
        ref={inputRef}
        type="file"
        multiple={multiple}
        accept={accept}
        className="hidden"
        onChange={(e) => {
          const files = Array.from(e.target.files || []);
          if (files.length > 0) onFiles(files);
          e.target.value = "";
        }}
      />
      {loading ? (
        <div className="text-gray-500">
          <div className="animate-spin inline-block w-8 h-8 border-[3px] border-gray-200 border-t-blue-500 rounded-full mb-3" />
          <p className="font-medium">{loadingText}</p>
        </div>
      ) : (
        <>
          <div className="text-5xl mb-3">{icon}</div>
          <p className="text-gray-700 font-semibold text-lg">{title}</p>
          <p className="text-gray-400 text-sm mt-1">{subtitle}</p>
        </>
      )}
    </div>
  );
}
