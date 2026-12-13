import React, { useEffect, useState } from 'react';
import { ExternalLink, ImageOff, Loader2 } from 'lucide-react';
import type { Api } from '../api';

interface AuthBlobImageProps {
  api: Api;
  src: string;
  alt: string;
  className?: string;
}

export const AuthBlobImage: React.FC<AuthBlobImageProps> = ({
  api,
  src,
  alt,
  className = 'max-h-64 w-auto object-contain rounded border border-outline-variant bg-white',
}) => {
  const [url, setUrl] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(true);
  const [failed, setFailed] = useState<string>('');

  useEffect(() => {
    let cancelled = false;
    let objUrl = '';
    setLoading(true);
    setFailed('');
    setUrl('');

    api
      .fetchBlob(src)
      .then((blob) => {
        if (cancelled) return;
        objUrl = URL.createObjectURL(blob);
        setUrl(objUrl);
      })
      .catch((e) => {
        if (!cancelled) setFailed(e instanceof Error ? e.message : 'Preview unavailable');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [api, src]);

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-[12px] text-on-surface-variant p-3 border border-outline-variant rounded bg-surface-container-low">
        <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />
        <span>Rendering page image...</span>
      </div>
    );
  }

  if (failed || !url) {
    return (
      <div className="flex items-center gap-2 text-[12px] text-on-surface-variant p-2.5 border border-outline-variant rounded bg-surface-container-low">
        <ImageOff className="w-4 h-4 shrink-0" aria-hidden="true" />
        <span>{failed || 'Image unavailable'}</span>
      </div>
    );
  }

  return (
    <div className="space-y-1.5">
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        title="Open full-size image in new tab"
        className="inline-block group relative"
      >
        <img src={url} alt={alt} className={className} />
        <span className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-secondary hover:underline">
          <ExternalLink className="w-3 h-3" aria-hidden="true" />
          <span>Open full image</span>
        </span>
      </a>
    </div>
  );
};
