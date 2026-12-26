// src/main.jsx
import React from 'react'
import ReactDOM from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import App from './App'
import RawSearch from './components/RawSearch'
import Dictionaries from './components/Dictionaries'
import Tools from './components/Tools'
import AssistantGuide from './components/AssistantGuide'
import './index.css'
// Registers <ecosystem-switcher> (the «أدوات التحليل اللغوي» menu in the header).
import './ecosystem-switcher'

const router = createBrowserRouter([
  {
    path: "/",
    element: <App />,
  },
  {
    path: "/ui/search/raw",
    element: <RawSearch />,
  },
  {
    path: "/dictionaries",
    element: <Dictionaries />,
  },
  {
    path: "/tools",
    element: <Tools />,
  },
  {
    path: "/ai",
    element: <AssistantGuide />,
  },
]);

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <RouterProvider router={router} />
  </React.StrictMode>,
)
