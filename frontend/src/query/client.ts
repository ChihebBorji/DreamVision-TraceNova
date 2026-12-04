import { QueryClient, QueryCache, MutationCache } from '@tanstack/react-query';
import { reportApiError } from '../collector/browser';
export const queryClient = new QueryClient({
  queryCache: new QueryCache({onError: error => { void reportApiError(error); }}),
  mutationCache: new MutationCache({onError: error => reportApiError(error)}),
  defaultOptions: {queries:{retry:false,staleTime:15000,refetchOnWindowFocus:false},mutations:{retry:false}},
});
