import React from 'react';
import { fmt } from '../sim/theme';

interface Props {
  rows: Array<Record<string, unknown>>;
  decimals?: number;
  note?: string;
}

export const DataTable: React.FC<Props> = ({ rows, decimals = 2, note }) => {
  if (!rows || rows.length === 0) {
    return (
      <div className="p-6 text-sm text-[#8fa1c0] bg-[#15213b] border border-[#263553] rounded">
        Belum ada data tabel.
      </div>
    );
  }
  const cols = Object.keys(rows[0]);

  return (
    <div className="flex flex-col gap-2">
      {note && <div className="text-xs text-[#fbbf24] px-1">{note}</div>}
      <div className="overflow-auto max-h-[540px] border border-[#263553] rounded bg-[#15213b]">
        <table className="w-full text-xs text-left border-collapse">
          <thead className="sticky top-0 z-10 bg-[#1b2a4a] text-[#2dd4bf] border-b border-[#263553]">
            <tr>
              {cols.map((c) => (
                <th key={c} className="px-3 py-2.5 font-semibold whitespace-nowrap">
                  {c.replace(/_/g, ' ')}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, rIdx) => (
              <tr
                key={rIdx}
                className={rIdx % 2 === 0 ? 'bg-[#15213b] hover:bg-[#1b2a4a]/70' : 'bg-[#111b33] hover:bg-[#1b2a4a]/70'}
              >
                {cols.map((c) => {
                  const val = row[c];
                  let disp: string;
                  if (typeof val === 'number') {
                    disp = Number.isFinite(val) ? fmt(val, decimals) : '-';
                  } else if (typeof val === 'boolean') {
                    disp = val ? 'Ya' : 'Tidak';
                  } else {
                    disp = String(val ?? '');
                  }
                  return (
                    <td key={c} className="px-3 py-2 border-t border-[#263553]/50 text-[#e8eefb] whitespace-nowrap">
                      {disp}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
