import { useEffect, useRef } from "react";
import type { GeneratedImage } from "../types";

interface Props {
  image: GeneratedImage | null;
  onClose: () => void;
}

export function Lightbox({ image, onClose }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (image) {
      dialog.showModal();
    } else {
      dialog.close();
    }
  }, [image]);

  // Handle backdrop clicks (clicks on the dialog element itself, outside the content)
  function handleClick(e: React.MouseEvent<HTMLDialogElement>) {
    if (e.target === dialogRef.current) {
      onClose();
    }
  }

  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: <dialog> receives native Escape-to-close via showModal(); onClick only handles backdrop-click detection
    <dialog ref={dialogRef} className="lightbox" onClick={handleClick} onClose={onClose}>
      {image && (
        <>
          <img src={image.url} alt={image.name} />
          {image.prompt && (
            <div className="prompt">
              <strong>{image.name}</strong>
              {"\n\n"}
              {image.prompt}
            </div>
          )}
        </>
      )}
    </dialog>
  );
}
