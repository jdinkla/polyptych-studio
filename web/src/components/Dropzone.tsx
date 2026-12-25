import { useRef, useState } from "react";

interface Props {
  file: File | null;
  onFile: (file: File) => void;
}

export function Dropzone({ file, onFile }: Props) {
  const [drag, setDrag] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  return (
    <button
      type="button"
      className={`dropzone${drag ? " drag" : ""}`}
      onClick={() => inputRef.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        const f = e.dataTransfer.files[0];
        if (f) onFile(f);
      }}
    >
      <input
        ref={inputRef}
        type="file"
        accept=".md,.markdown,.txt"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onFile(f);
        }}
      />
      {file ? (
        <>
          <strong>{file.name}</strong>
          <div className="file">{(file.size / 1024).toFixed(1)} KB · click to replace</div>
        </>
      ) : (
        <>
          <strong>Drop a source document</strong>
          <div>or click to browse — .md, .markdown, .txt</div>
        </>
      )}
    </button>
  );
}
