"use client";

import React, { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { uploadLocalPaper } from "@/lib/api";

const ALLOWED_EXTENSIONS = [".pdf", ".tex", ".zip"];
const MAX_FILE_SIZE_MB = 50;

interface LocalPaperUploadProps {
  // Optional callback if the parent page handles job polling directly
  onJobStarted?: (jobId: string, paperId: string) => void;
}

export default function LocalPaperUpload({
  onJobStarted,
}: LocalPaperUploadProps) {
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const validateFile = (file: File): string | null => {
    const lowerName = file.name.toLowerCase();
    const isAllowed = ALLOWED_EXTENSIONS.some((ext) =>
      lowerName.endsWith(ext)
    );
    if (!isAllowed) {
      return "Only .pdf, .tex, and .zip files are supported.";
    }
    if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
      return `File size must be under ${MAX_FILE_SIZE_MB} MB.`;
    }
    return null;
  };

  const handleFileSelect = (file: File | undefined) => {
    setError(null);
    if (!file) return;

    const validationError = validateFile(file);
    if (validationError) {
      setSelectedFile(null);
      setError(validationError);
      return;
    }
    setSelectedFile(file);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const droppedFile = e.dataTransfer.files?.[0];
    handleFileSelect(droppedFile);
  };

  const handleSubmit = async () => {
    if (!selectedFile || isUploading) return;

    setIsUploading(true);
    setError(null);

    try {
      const { job_id, paper_id } = await uploadLocalPaper(selectedFile);

      if (onJobStarted) {
        onJobStarted(job_id, paper_id);
      } else {
        // Default: navigate to the existing paper/job status route
        router.push(`/abs/${encodeURIComponent(paper_id)}?job=${encodeURIComponent(job_id)}`);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unexpected error during upload."
      );
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div className="w-full max-w-xl mx-auto space-y-4">
      {/* Drop zone */}
      <div
        onClick={() => fileInputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={`cursor-pointer rounded-xl border-2 border-dashed p-8 text-center transition-colors ${
          isDragging
            ? "border-blue-500 bg-blue-500/10"
            : "border-zinc-700 hover:border-zinc-500 bg-zinc-900/50"
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,.tex,.zip"
          className="hidden"
          onChange={(e) => handleFileSelect(e.target.files?.[0])}
        />

        {selectedFile ? (
          <div className="space-y-1">
            <p className="text-sm font-medium text-zinc-100">
              {selectedFile.name}
            </p>
            <p className="text-xs text-zinc-400">
              {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB (Click to change)
            </p>
          </div>
        ) : (
          <div className="space-y-1">
            <p className="text-sm font-medium text-zinc-200">
              Drop your PDF, .tex, or .zip archive here
            </p>
            <p className="text-xs text-zinc-400">
              Supports single PDFs, standalone .tex files, and Overleaf .zip projects (max {MAX_FILE_SIZE_MB} MB)
            </p>
          </div>
        )}
      </div>

      {/* Error banner */}
      {error && (
        <p className="text-sm text-red-400 text-center" role="alert">
          {error}
        </p>
      )}

      {/* Submit button */}
      <button
        type="button"
        disabled={!selectedFile || isUploading}
        onClick={handleSubmit}
        className="w-full rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {isUploading ? "Uploading & Parsing..." : "Generate Visual Story"}
      </button>
    </div>
  );
}
