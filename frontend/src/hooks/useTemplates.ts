import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';
import type { ExportTemplate, VoucherMeta } from '../types';

export type TemplatePayload = Omit<ExportTemplate, 'id' | 'created_at' | 'updated_at' | 'is_system'> & {
  id?: number;
};

export const useTemplates = () => {
  return useQuery({
    queryKey: ['templates'],
    queryFn: async () => {
      const { data } = await apiClient.get<ExportTemplate[]>('/api/templates');
      return data;
    },
  });
};

export const useTemplate = (id?: number) => {
  return useQuery({
    queryKey: ['template', id],
    queryFn: async () => {
      if (!id) return null;
      const { data } = await apiClient.get<ExportTemplate>(`/api/templates/${id}`);
      return data;
    },
    enabled: !!id,
  });
};

export const useDefaultTemplate = () => {
  return useQuery({
    queryKey: ['templates', 'default'],
    queryFn: async () => {
      try {
        const { data } = await apiClient.get<ExportTemplate>('/api/templates/default');
        return data;
      } catch (err) {
        return null;
      }
    },
  });
};

export const useCreateTemplate = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: TemplatePayload) => {
      const { data } = await apiClient.post<ExportTemplate>('/api/templates', payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
    },
  });
};

export const useUpdateTemplate = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, payload }: { id: number; payload: Partial<TemplatePayload> }) => {
      const { data } = await apiClient.put<ExportTemplate>(`/api/templates/${id}`, payload);
      return data;
    },
    onSuccess: (data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      queryClient.invalidateQueries({ queryKey: ['template', variables.id] });
      if (data.is_default) {
        queryClient.invalidateQueries({ queryKey: ['templates', 'default'] });
      }
    },
  });
};

export const useDeleteTemplate = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await apiClient.delete<{ status: string; message: string }>(`/api/templates/${id}`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      queryClient.invalidateQueries({ queryKey: ['templates', 'default'] });
    },
  });
};

export const useDuplicateTemplate = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await apiClient.post<ExportTemplate>(`/api/templates/${id}/duplicate`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
    },
  });
};

export const useSetDefaultTemplate = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await apiClient.post<ExportTemplate>(`/api/templates/${id}/set-default`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      queryClient.invalidateQueries({ queryKey: ['templates', 'default'] });
    },
  });
};

export const useUploadLogo = () => {
  return useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      const { data } = await apiClient.post<{ status: string; logo_url: string }>(
        '/api/templates/upload-logo',
        formData,
        {
          headers: {
            'Content-Type': 'multipart/form-data',
          },
        }
      );
      return data;
    },
  });
};


/** Defaults, suggestions and placeholders for the purchase-voucher format editor. */
export const useVoucherMeta = () => {
  return useQuery({
    queryKey: ['templates', 'meta', 'voucher'],
    queryFn: async () => {
      const { data } = await apiClient.get<VoucherMeta>('/api/templates/meta/voucher');
      return data;
    },
    staleTime: Infinity,
  });
};
