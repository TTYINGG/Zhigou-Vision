const api = require('./api');
module.exports = {
  map: () => api.request('/api/store-map'),
  saveMap: (layout,revision) => api.request('/api/admin/store-layout',{method:'PUT',data:{layout,revision}}),
  documents: () => api.request('/api/admin/knowledge'),
  saveDocument: doc => api.request('/api/admin/knowledge'+(doc.id?'/'+doc.id:''),{method:doc.id?'PUT':'POST',data:{...doc,...(doc.id?{expected_revision:doc.revision}:{})}}),
  deleteDocument: (id,revision) => api.request('/api/admin/knowledge/'+id,{method:'DELETE',data:{expected_revision:revision}}),
  products: () => api.request('/api/admin/products'),
  saveProduct: (id,data) => api.request('/api/admin/products'+(id?'/'+id:''),{method:id?'PUT':'POST',data}),
  plan: (purpose,use_knowledge=true) => api.request('/api/shopping/plan',{method:'POST',data:{purpose,use_knowledge},timeout:60000}),
};
