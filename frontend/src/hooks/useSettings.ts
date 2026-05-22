import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';

export interface AvailableField {
  name: string;
  label: string;
  description: string;
  category: string;
  db_column: string;
}

export interface FieldConfig {
  active_fields: string[];
  table_columns: string[];
  detail_fields: string[];
  export_columns: string[];
}

export interface Preset {
  name: string;
  description: string;
  active_fields: string[];
  table_columns: string[];
  detail_fields: string[];
  export_columns?: string[];
}

export function useFieldConfig() {
  return useQuery({
    queryKey: ['field-config'],
    queryFn: async () => {
      const { data } = await apiClient.get<FieldConfig>('/api/settings/fields');
      return data;
    },
    staleTime: 5 * 60 * 1000, // cache for 5 minutes — settings rarely change
  });
}

export function useAvailableFields() {
  return useQuery({
    queryKey: ['available-fields'],
    queryFn: async () => {
      const { data } = await apiClient.get<AvailableField[]>('/api/settings/fields/available');
      return data;
    },
  });
}

export function usePresets() {
  return useQuery({
    queryKey: ['presets'],
    queryFn: async () => {
      const { data } = await apiClient.get<Record<string, Preset>>('/api/settings/presets');
      return data;
    },
  });
}

export function useUpdateFieldConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (config: FieldConfig) => {
      const { data } = await apiClient.put('/api/settings/fields', config);
      return data;
    },
    onMutate: async (newConfig: FieldConfig) => {
      // Cancel outstanding refetches so they don't overwrite our optimistic update
      await qc.cancelQueries({ queryKey: ['field-config'] });

      // Snapshot the previous value
      const previousConfig = qc.getQueryData<FieldConfig>(['field-config']);

      // Optimistically update to the new value instantly
      qc.setQueryData(['field-config'], newConfig);

      // Return a context object with the snapshotted value
      return { previousConfig };
    },
    onError: (_err, _newConfig, context) => {
      // Rollback to the previous value if mutation fails
      if (context?.previousConfig) {
        qc.setQueryData(['field-config'], context.previousConfig);
      }
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['field-config'] });
    },
  });
}

export function useApplyPreset() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (presetName: string) => {
      const { data } = await apiClient.post<{ status: string; preset: string; config: FieldConfig }>(`/api/settings/presets/${presetName}/apply`);
      return data;
    },
    onSuccess: (data) => {
      if (data?.config) {
        qc.setQueryData(['field-config'], data.config);
      }
      qc.invalidateQueries({ queryKey: ['field-config'] });
    },
  });
}
