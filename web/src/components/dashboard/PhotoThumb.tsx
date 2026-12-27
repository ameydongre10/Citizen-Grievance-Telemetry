"use client";

import { useState } from "react";
import { ImageOff } from "lucide-react";
import { formatIstTimestamp } from "@/components/ui";
import { getPhotoUrl } from "@/lib/api";

export interface PhotoThumbProps {
  photoId: string;
  photoType: string;
  createdAt: string;
}

export function PhotoThumb({ photoId, photoType, createdAt }: PhotoThumbProps) {
  const [failed, setFailed] = useState(false);

  return (
    <div className="overflow-hidden rounded-control border border-border bg-background">
      {failed ? (
        <div className="flex h-28 w-full flex-col items-center justify-center gap-1 bg-background px-2 text-center text-xs text-muted">
          <ImageOff className="h-5 w-5 shrink-0" aria-hidden="true" />
          <span>Photo unavailable</span>
        </div>
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={getPhotoUrl(photoId)}
          alt={`${photoType} evidence photo`}
          onError={() => setFailed(true)}
          className="h-28 w-full object-cover"
        />
      )}
      <div className="px-2 py-1 text-xs font-medium capitalize text-muted">
        {photoType} · {formatIstTimestamp(createdAt)}
      </div>
    </div>
  );
}
