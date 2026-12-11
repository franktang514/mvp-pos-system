import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', loadComponent: () => import('./pages/home/home.component').then(m => m.HomeComponent) },
  { path: 'customer', loadComponent: () => import('./pages/customer/customer.component').then(m => m.CustomerComponent) },
  { path: 'staff', loadComponent: () => import('./pages/staff/staff.component').then(m => m.StaffComponent) },
  { path: 'manager', loadComponent: () => import('./pages/manager/manager.component').then(m => m.ManagerComponent) },
  { path: '**', redirectTo: '' },
];
