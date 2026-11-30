import { useId } from "react";

import { listMediaFolders } from "../api/admin";
import { useAsync } from "../hooks/useAsync";

interface Props {
  value: string;
  onChange: (value: string) => void;
}

/** Folder of a channel, relative to the media root: pick a suggestion or type it. */
export function FolderInput({ value, onChange }: Props) {
  const { data, error } = useAsync(listMediaFolders);
  const listId = useId();
  const typed = value.trim().replace(/\/+$/, "");
  const known = data?.folders.find((folder) => folder.path === typed);

  return (
    <label className="field">
      Pasta dos vídeos
      <input
        list={listId}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="friends"
        required
      />
      <datalist id={listId}>
        {data?.folders.map((folder) => (
          <option key={folder.path} value={folder.path}>
            {folder.video_count} vídeo(s)
            {folder.channel ? ` · já usada por ${folder.channel}` : ""}
          </option>
        ))}
      </datalist>
      {error && <span className="error">{error}</span>}
      {data && (
        <span className="muted">
          Relativa à raiz de mídia <code>{data.media_root}</code>.{" "}
          {typed && (known ? `${known.video_count} vídeo(s) encontrados.` : "Pasta não encontrada.")}
        </span>
      )}
    </label>
  );
}
