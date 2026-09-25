import type { SignatureBlock } from '../../types';
import { 
  Plus, 
  Trash2, 
  AlignLeft, 
  AlignCenter, 
  AlignRight,
  Signature
} from 'lucide-react';

interface SignatureDesignerProps {
  signatures: SignatureBlock[];
  onChange: (sigs: SignatureBlock[]) => void;
}

export default function SignatureDesigner({ signatures, onChange }: SignatureDesignerProps) {
  const handleAddSignature = () => {
    const newSig: SignatureBlock = {
      role: 'Warden',
      label: 'Signature of Warden',
      position: signatures.length === 0 ? 'left' : signatures.length === 1 ? 'right' : 'center',
      required: true
    };
    onChange([...signatures, newSig]);
  };

  const handleRemoveSignature = (index: number) => {
    onChange(signatures.filter((_, idx) => idx !== index));
  };

  const handleUpdateSignature = (index: number, key: keyof SignatureBlock, value: any) => {
    const newSigs = [...signatures];
    newSigs[index] = {
      ...newSigs[index],
      [key]: value
    };
    onChange(newSigs);
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <div>
          <label className="text-xs font-bold text-slate-700 uppercase tracking-wider flex items-center gap-1.5">
            <Signature size={15} className="text-[#1F4E79]" />
            Signature Blocks
          </label>
          <p className="text-[11px] text-slate-500 leading-relaxed mt-0.5">
            Configure signature sign-off lines at the bottom of the document.
          </p>
        </div>
        <button
          type="button"
          onClick={handleAddSignature}
          className="flex items-center gap-1 rounded bg-[#F2F7FB] border border-[#1f4e79]/20 hover:bg-[#1f4e79]/10 text-xs font-bold text-[#1F4E79] px-2.5 py-1.5 transition-all"
        >
          <Plus size={14} />
          Add Signature
        </button>
      </div>

      {signatures.length === 0 ? (
        <div className="text-center py-8 border border-dashed border-slate-200 rounded-2xl text-slate-400 text-xs font-medium bg-slate-50/30">
          No signatures configured. Click "Add Signature" to add sign-off lines.
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          {signatures.map((sig, index) => (
            <div 
              key={index} 
              className="flex flex-col gap-3 p-3 bg-white border border-slate-200 rounded-xl hover:border-slate-300 shadow-sm relative transition-all"
            >
              <button
                type="button"
                onClick={() => handleRemoveSignature(index)}
                className="absolute top-3 right-3 p-1 rounded text-red-500 hover:bg-red-50"
                title="Remove Signature Block"
              >
                <Trash2 size={15} />
              </button>

              <span className="text-[10px] font-bold text-slate-400 uppercase">
                Signature Block #{index + 1}
              </span>

              <div className="grid grid-cols-2 gap-3 text-xs">
                {/* Role */}
                <div className="flex flex-col gap-1">
                  <label className="text-[10px] font-bold text-slate-500">Signatory Role</label>
                  <input
                    type="text"
                    value={sig.role}
                    onChange={(e) => handleUpdateSignature(index, 'role', e.target.value)}
                    placeholder="e.g., Warden, Accountant"
                    className="w-full text-xs p-2 rounded-lg border border-slate-200 focus:outline-none focus:border-[#1F4E79] bg-slate-50/30"
                  />
                </div>

                {/* Label */}
                <div className="flex flex-col gap-1">
                  <label className="text-[10px] font-bold text-slate-500">Display Label</label>
                  <input
                    type="text"
                    value={sig.label}
                    onChange={(e) => handleUpdateSignature(index, 'label', e.target.value)}
                    placeholder="e.g., (Sign and Seal)"
                    className="w-full text-xs p-2 rounded-lg border border-slate-200 focus:outline-none focus:border-[#1F4E79] bg-slate-50/30"
                  />
                </div>

                {/* Position */}
                <div className="flex flex-col gap-1 col-span-2">
                  <label className="text-[10px] font-bold text-slate-500 mb-1">Layout Position</label>
                  <div className="flex gap-2">
                    {(['left', 'center', 'right'] as const).map((pos) => (
                      <button
                        key={pos}
                        type="button"
                        onClick={() => handleUpdateSignature(index, 'position', pos)}
                        className={`flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold flex-1 transition-all ${
                          sig.position === pos
                            ? 'bg-slate-100 text-[#1F4E79] border-slate-300 font-bold'
                            : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                        }`}
                      >
                        {pos === 'left' ? (
                          <>
                            <AlignLeft size={12} />
                            Left Side
                          </>
                        ) : pos === 'center' ? (
                          <>
                            <AlignCenter size={12} />
                            Center
                          </>
                        ) : (
                          <>
                            <AlignRight size={12} />
                            Right Side
                          </>
                        )}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
