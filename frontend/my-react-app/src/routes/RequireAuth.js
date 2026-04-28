import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { api } from '../lib/api';

export function RequireAuth({ children }) {
  const token = (api.token.get() || '').trim();
  const location = useLocation();

  if (!token || token === 'null' || token === 'undefined') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return children;
}

