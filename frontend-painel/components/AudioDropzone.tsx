"use client";

import { useRef, useState } from "react";
import { ACCEPT_AUDIO, formatarTamanhoArquivo } from "../lib/bibliotecaAudio";

type Props = {
  id?: string;
  arquivos: File[];
  onChange: (arquivos: File[]) => void;
  multiple?: boolean;
  disabled?: boolean;
  hint?: string;
};

function mesclarArquivos(atuais: File[], novos: File[], multiple: boolean): File[] {
  if (!multiple) return novos.slice(0, 1);
  const chaves = new Set(atuais.map((f) => `${f.name}:${f.size}:${f.lastModified}`));
  const resultado = [...atuais];
  for (const arquivo of novos) {
    const chave = `${arquivo.name}:${arquivo.size}:${arquivo.lastModified}`;
    if (!chaves.has(chave)) {
      chaves.add(chave);
      resultado.push(arquivo);
    }
  }
  return resultado;
}

export default function AudioDropzone({
  id,
  arquivos,
  onChange,
  multiple = true,
  disabled = false,
  hint,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [arrastando, setArrastando] = useState(false);

  function adicionar(lista: FileList | File[] | null) {
    if (!lista || disabled) return;
    const novos = Array.from(lista);
    if (novos.length === 0) return;
    onChange(mesclarArquivos(arquivos, novos, multiple));
  }

  function remover(indice: number) {
    onChange(arquivos.filter((_, i) => i !== indice));
  }

  return (
    <div className="space-y-2">
      <div
        role="button"
        tabIndex={disabled ? -1 : 0}
        aria-label={multiple ? "Arraste arquivos de áudio ou clique para selecionar vários" : "Arraste um arquivo de áudio ou clique para selecionar"}
        onClick={() => !disabled && inputRef.current?.click()}
        onKeyDown={(e) => {
          if (!disabled && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setArrastando(true);
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node)) {
            setArrastando(false);
          }
        }}
        onDrop={(e) => {
          e.preventDefault();
          setArrastando(false);
          adicionar(e.dataTransfer.files);
        }}
        className={`rounded-xl border border-dashed px-4 py-4 text-center transition-all duration-150 ease-out cursor-pointer ${
          disabled ? "opacity-50 cursor-not-allowed border-border" : ""
        } ${
          arrastando
            ? "border-acento-claro bg-acento/10 ring-2 ring-acento-claro/20"
            : "border-border-strong bg-bg/50 hover:border-acento-claro/50 hover:bg-fg/5"
        }`}
      >
        <input
          ref={inputRef}
          id={id}
          type="file"
          multiple={multiple}
          disabled={disabled}
          accept={ACCEPT_AUDIO}
          onChange={(e) => {
            adicionar(e.target.files);
            e.target.value = "";
          }}
          className="sr-only"
        />
        <p className="text-sm font-medium text-fg">
          {arrastando
            ? "Solte os áudios aqui"
            : multiple
              ? "Arraste vários áudios aqui ou clique para selecionar"
              : "Arraste o áudio aqui ou clique para selecionar"}
        </p>
        <p className="text-xs text-fg/65 mt-1">
          {hint ?? "mp3, m4a, wav ou ogg · até 15MB cada"}
        </p>
      </div>

      {arquivos.length > 0 && (
        <ul className="max-h-36 overflow-y-auto space-y-1">
          {arquivos.map((arquivo, indice) => (
            <li
              key={`${arquivo.name}-${arquivo.size}-${indice}`}
              className="flex items-center gap-2 rounded-lg border border-border bg-bg px-2.5 py-1.5 text-xs"
            >
              <span className="min-w-0 flex-1 truncate font-medium text-fg">{arquivo.name}</span>
              <span className="shrink-0 font-mono text-fg/65">{formatarTamanhoArquivo(arquivo.size)}</span>
              <button
                type="button"
                onClick={() => remover(indice)}
                aria-label={`Remover ${arquivo.name}`}
                className="shrink-0 rounded px-1 text-laranja hover:bg-laranja/10"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
