const toggle=document.querySelector('.toggle');
if(toggle)toggle.onclick=()=>{
 const field=document.querySelector('#password');
 field.type=field.type==='password'?'text':'password';
 toggle.textContent=field.type==='password'?'Показать':'Скрыть';
 toggle.setAttribute('aria-label',toggle.textContent+' пароль');
};
const form=document.querySelector('.checkout');
if(form){
 const rows=Array.from(form.querySelectorAll('.pair')),add=form.querySelector('.add'),method=form.querySelector('#delivery_method'),address=form.querySelector('#pickup_address');
 const recalc=()=>{
  let total=0;
  for(const row of rows){
   const input=row.querySelector('input'),service=row.querySelector('select');
   input.required=!row.hidden && !!service.value;
   service.required=!row.hidden && !!input.value.trim();
   if(!row.hidden && service.value) total+=Number(service.selectedOptions[0].dataset.price);
  }
  document.querySelector('#total').textContent=total.toLocaleString('ru-RU')+' ₽';
  add.hidden=rows.every(r=>!r.hidden);
  address.required=method.value==='courier';
  address.disabled=!address.required;
  document.querySelector('#address').hidden=!address.required;
 };
 rows.forEach((row,i)=>{
  row.hidden=i>0&&!row.querySelector('input').value&&!row.querySelector('select').value;
  row.querySelector('button').onclick=()=>{
   row.querySelector('input').value='';row.querySelector('select').value='';
   if(i)row.hidden=true;
   recalc();
  };
 });
 add.onclick=()=>{const r=rows.find(r=>r.hidden);if(r){r.hidden=false;r.querySelector('input').focus();recalc()}};
 form.addEventListener('input',recalc);form.addEventListener('change',recalc);recalc();
}
document.querySelectorAll('table').forEach(t=>{
 const box=document.createElement('div');box.className='tablebox';t.before(box);box.append(t);
});
document.querySelectorAll('table').forEach(t=>{
 const labels=Array.from(t.rows[0].cells,c=>c.textContent);
 Array.from(t.rows).slice(1).forEach(row=>{
  if(row.cells.length===labels.length)Array.from(row.cells).forEach((cell,i)=>cell.dataset.label=labels[i]);
 });
 t.classList.add('responsive');
});

document.querySelectorAll('.dcperson').forEach(form => {
  form.addEventListener('submit', event => {
    const question = event.submitter?.dataset.ask;
    if (question && !window.confirm(question)) event.preventDefault();
  });
});
