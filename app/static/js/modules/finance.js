/* Personal Finance page (original: glowup-finance/src/templates/dashboard_tabs.html, inline script).
   GlowUp changes: API under /finance with the CSRF header, platform toast + confirm dialog,
   chart colours from the validated categorical palette, the language switch scoped to this module. */
const finRoot = document.getElementById('fin-root');
function finFetch(url, opts = {}) {
    const headers = Object.assign({ 'X-CSRF-Token': GlowUp.csrf(), 'Accept': 'application/json' }, opts.headers || {});
    return fetch(url.startsWith('/api/') ? '/finance' + url : url, Object.assign({}, opts, { headers, credentials: 'same-origin' }))
        .then(res => { if (res.status === 401) location.href = '/login?next=/finance/'; return res; });
}
async function confirmAsk(text) { return GlowUp.ask(text); }
const PALETTE = { light: ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'],
                  dark: ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'] };
const series = () => PALETTE[GlowUp.isDark() ? 'dark' : 'light'];
if (window.Chart) {
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = getComputedStyle(document.body).getPropertyValue('--muted').trim();
    Chart.defaults.borderColor = getComputedStyle(document.body).getPropertyValue('--line').trim();
    Chart.defaults.locale = 'en-US';
}
// البيانات الأساسية
let userData = {
    predicted: 0,
    riskLevel: "Low",
    monthlyExpenses: [0, 0, 0, 0, 0, 0],
    expenseLabels: ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو']
};

let categoryChart = null;
let homeCategoryChart = null;
let trendChart = null;
let predictionChart = null;

// جلب البيانات من السيرفر (API)
async function fetchDashboardData() {
    try {
        const response = await finFetch('/api/monthly-summary');
        const data = await response.json();

        // تحديث بطاقات الملخص في الصفحة الرئيسية
        document.getElementById('summary-income').textContent = `ج.م ${data.total_income.toLocaleString('en-US')}`;
        document.getElementById('summary-expense').textContent = `ج.م ${data.total_expense.toLocaleString('en-US')}`;
        document.getElementById('summary-savings').textContent = `ج.م ${data.savings_potential.toLocaleString('en-US')}`;

        // تحديث الأرقام في تبويب "التحليلات"
        const analyticsIncome = document.getElementById('analytics-income');
        if (analyticsIncome) analyticsIncome.textContent = `ج.م ${data.total_income.toLocaleString('en-US')}`;
        const analyticsExpense = document.getElementById('analytics-expense');
        if (analyticsExpense) analyticsExpense.textContent = `ج.م ${data.total_expense.toLocaleString('en-US')}`;
        const analyticsSavings = document.getElementById('analytics-savings');
        if (analyticsSavings) analyticsSavings.textContent = `ج.م ${data.savings_potential.toLocaleString('en-US')}`;

        // تحديث الرسم البياني الرئيسي
        fetchAnalytics();

        // جلب المعاملات لعرض آخر 5 في الصفحة الرئيسية
        const transResponse = await finFetch('/api/transactions');
        const transactions = await transResponse.json();
        updateRecentTransactionsSummary(transactions);

        updateRecentTransactions(); // تحديث بقية الجداول

        // جلب الالتزامات لعرضها في الصفحة الرئيسية
        const obligationsResponse = await finFetch('/api/obligations');
        const obligations = await obligationsResponse.json();
        updateObligationsSummary(obligations);

    } catch (error) {
        console.error('خطأ في جلب البيانات:', error);
    }
}

function updateRecentTransactionsSummary(transactions) {
    const container = document.getElementById('recent-transactions-summary');
    if (!container) return;

    if (transactions.length === 0) {
        container.innerHTML = '<p style="color: var(--muted); padding: 10px;">لا توجد معاملات بعد</p>';
        return;
    }

    let html = '<div class="table-scroll"><table class=""><colgroup><col style="width:25%"><col style="width:35%"><col style="width:40%"></colgroup><thead><tr><th>النوع</th><th>الفئة</th><th>المبلغ</th></tr></thead><tbody>';
    transactions.slice(0, 5).forEach(t => {
        const typeLabel = t.txn_type === 'Income' ? 'دخل' : 'مصروف';
        const typeColor = t.txn_type === 'Income' ? 'var(--ok)' : 'var(--far)';
        html += `
            <tr>
                <td style="color: ${typeColor}; font-weight: bold;">${typeLabel}</td>
                <td>${escapeHtml(catLabel(t.category)) || '-'}</td>
                <td>ج.م ${parseFloat(t.amount).toLocaleString('en-US')}</td>
            </tr>
        `;
    });
    html += '</tbody></table></div>';
    container.innerHTML = html;
}

function updateObligationsSummary(obligations) {
    const container = document.getElementById('obligations-summary');
    if (!container) return;

    if (obligations.length === 0) {
        container.innerHTML = '<p style="color: var(--muted); padding: 10px;">' + t('sg-no-goals') + '</p>';
        return;
    }

    let html = '<div class="table-scroll"><table class=""><colgroup><col style="width:24%"><col style="width:26%"><col style="width:28%"><col style="width:22%"></colgroup><thead><tr><th data-i18n="obligation-table-category">الفئة</th><th data-i18n="obligation-table-amount">المبلغ</th><th data-i18n="obligation-table-due">تاريخ الاستحقاق</th><th data-i18n="obligation-table-status">الحالة</th></tr></thead><tbody>';
    obligations.forEach(o => {
        const today = new Date();
        const dueDate = new Date(o.due_date);
        const daysUntilDue = Math.ceil((dueDate - today) / (1000 * 60 * 60 * 24));
        const statusKey = o.paid ? 'paid' : (daysUntilDue < 0 ? 'overdue' : daysUntilDue <= 7 ? 'due-soon' : 'upcoming');
        const status = statusLabel(statusKey);
        const statusColor = o.paid ? 'var(--ok)' : (daysUntilDue < 0 ? 'var(--far)' : daysUntilDue <= 7 ? 'var(--near)' : 'var(--ok)');

        html += `
            <tr>
                <td>${escapeHtml(catLabel(o.category)) || '-'}</td>
                <td>ج.م ${parseFloat(o.amount).toLocaleString('en-US')}</td>
                <td>
                    <span style="color: ${statusColor}; font-weight: bold;">${status}</span>
                    <br>
                    <small>${o.due_date}</small>
                </td>
                <td>
                    <input type="checkbox" class="paid-checkbox" id="paid-summary-${o.id}" onchange="toggleObligationPaidStatus(${o.id}, this.checked)" ${o.paid ? 'checked' : ''}>
                    <label for="paid-summary-${o.id}" class="paid-label" data-i18n="status-paid">مدفوع</label>
                </td>
            </tr>
        `;
    });
    html += '</tbody></table></div>';
    container.innerHTML = html;
}

async function updateRecentTransactions() {
    try {
        const response = await finFetch('/api/transactions');
        const transactions = await response.json();

        // تحديث جدول "آخر المصروفات" في تبويب المصروفات (فلترة المصروفات فقط)
        const recentContainer = document.getElementById('recent-transactions');
        if (recentContainer) {
            const expenses = transactions.filter(t => t.txn_type === 'Expense');
            if (expenses.length === 0) {
                recentContainer.innerHTML = '<p style="color: var(--muted); padding: 10px;">لا توجد مصروفات بعد</p>';
            } else {
                let html = '<div class="table-scroll"><table class="data-table"><colgroup><col style="width:22%"><col style="width:22%"><col style="width:26%"><col style="width:18%"><col style="width:12%"></colgroup><thead><tr><th>الفئة</th><th>المبلغ</th><th>الوصف</th><th>التاريخ</th><th>حذف</th></tr></thead><tbody>';
                expenses.forEach(txn => {
                    const typeColor = 'var(--far)';
                    html += `
                        <tr class="expense-item" data-id="${txn.id}">
                            <td><div class="expense-category">${escapeHtml(catLabel(txn.category)) || '-'}</div></td>
                            <td class="expense-amount">ج.م ${parseFloat(txn.amount).toLocaleString('en-US')}</td>
                            <td>${escapeHtml(txn.description) || '-'}</td>
                            <td class="nowrap">${txn.txn_date}</td>
                            <td>
                                <div class="row-actions">
                                    <button onclick="deleteTransaction(${txn.id})" class="row-del" title="حذف المعاملة">X</button>
                                </div>
                            </td>
                        </tr>
                    `;
                });
                html += '</tbody></table></div>';
                recentContainer.innerHTML = html;
            }
        }

        // تحديث جدول "مصادر الدخل" في تبويب الدخل
        const incomeContainer = document.getElementById('income-table-container');
        if (incomeContainer) {
            const incomes = transactions.filter(t => t.txn_type === 'Income');
            if (incomes.length === 0) {
                incomeContainer.innerHTML = '<p style="color: var(--muted); padding: 10px;">لا توجد بيانات دخل بعد</p>';
            } else {
                let html = '<div class="table-scroll"><table class="data-table"><colgroup><col style="width:25%"><col style="width:24%"><col style="width:25%"><col style="width:18%"><col style="width:8%"></colgroup><thead><tr><th>المصدر</th><th>المبلغ</th><th>الوصف</th><th>التاريخ</th><th>حذف</th></tr></thead><tbody>';
                incomes.forEach(txn => {
                    html += `
                        <tr class="expense-item" data-id="${txn.id}">
                            <td><div class="expense-category">${escapeHtml(catLabel(txn.category)) || '-'}</div></td>
                            <td class="expense-amount" style="color: var(--ok);">ج.م ${parseFloat(txn.amount).toLocaleString('en-US')}</td>
                            <td>${escapeHtml(txn.description) || '-'}</td>
                            <td class="nowrap">${txn.txn_date}</td>
                            <td>
                                <div class="row-actions">
                                    <button onclick="deleteTransaction(${txn.id})" class="row-del" title="حذف المعاملة">X</button>
                                </div>
                            </td>
                        </tr>
                    `;
                });
                html += '</tbody></table></div>';
                incomeContainer.innerHTML = html;
            }
        }

        // تحديث جدول الالتزامات
        await updateObligationsTable();

    } catch (error) {
        console.error('خطأ في جلب المعاملات:', error);
    }
}

async function updateObligationsTable() {
    try {
        const response = await finFetch('/api/obligations');
        const obligations = await response.json();

        const obligationsContainer = document.getElementById('obligations-table');
        if (obligationsContainer) {
            if (obligations.length === 0) {
                obligationsContainer.innerHTML = '<p style="color: var(--muted); padding: 10px;">' + t('sg-no-goals') + '</p>';
            } else {
                let html = '<div class="table-scroll"><table class="data-table"><colgroup><col style="width:17%"><col style="width:17%"><col style="width:19%"><col style="width:20%"><col style="width:27%"></colgroup><thead><tr><th data-i18n="obligation-table-category">الفئة</th><th data-i18n="obligation-table-amount">المبلغ</th><th data-i18n="obligation-table-due">تاريخ الاستحقاق</th><th data-i18n="obligation-table-desc">الوصف</th><th data-i18n="obligation-table-status">الحالة</th></tr></thead><tbody>';
                obligations.forEach(ob => {
                    const today = new Date();
                    const dueDate = new Date(ob.due_date);
                    const daysUntilDue = Math.ceil((dueDate - today) / (1000 * 60 * 60 * 24));
                    const statusKey = ob.paid ? 'paid' : (daysUntilDue < 0 ? 'overdue' : daysUntilDue <= 7 ? 'due-soon' : 'upcoming');
                    const status = statusLabel(statusKey);
                    const statusColor = ob.paid ? 'var(--ok)' : (daysUntilDue < 0 ? 'var(--far)' : daysUntilDue <= 7 ? 'var(--near)' : 'var(--ok)');

                    html += `
                        <tr class="expense-item${ob.paid ? ' paid' : ''}" data-id="${ob.id}">
                            <td><div class="expense-category">${escapeHtml(catLabel(ob.category)) || '-'}</div></td>
                            <td class="expense-amount">${ob.paid ? '<del>' : ''}ج.م ${parseFloat(ob.amount).toLocaleString('en-US')}${ob.paid ? '</del>' : ''}</td>
                            <td>
                                <span style="color: ${statusColor}; font-weight: bold;">${status}</span>
                                <br>
                                <small>${ob.due_date}</small>
                            </td>
                            <td>${escapeHtml(ob.description) || '-'}</td>
                            <td>
                                <div class="row-actions">
                                    <input type="checkbox" class="paid-checkbox" id="paid-obligation-${ob.id}" onchange="toggleObligationPaidStatus(${ob.id}, this.checked)" ${ob.paid ? 'checked' : ''}>
                                    <label for="paid-obligation-${ob.id}" class="paid-label" data-i18n="status-paid">مدفوع</label>
                                    <button onclick="deleteObligation(${ob.id})" class="row-del" title="حذف الالتزام">X</button>
                                </div>
                            </td>
                        </tr>
                    `;
                });
                html += '</tbody></table></div>';
                obligationsContainer.innerHTML = html;
            }
        }
    } catch (error) {
        console.error('خطأ في جلب الالتزامات:', error);
    }
}

async function deleteTransaction(txnId) {
    if (!(await confirmAsk('هل أنت متأكد من حذف هذه المعاملة؟'))) return;

    try {
        const response = await finFetch(`/api/transactions/${txnId}`, {
            method: 'DELETE'
        });

        const result = await response.json();
        if (result.status === 'success') {
            showToast('تم حذف المعاملة بنجاح!');
            fetchDashboardData();
            updateRecentTransactions();
        } else {
            showToast('خطأ: ' + result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

async function deleteObligation(obligationId) {
    if (!(await confirmAsk('هل أنت متأكد من حذف هذا الالتزام؟'))) return;

    try {
        const response = await finFetch(`/api/obligations/${obligationId}`, {
            method: 'DELETE'
        });

        const result = await response.json();
        if (result.status === 'success') {
            showToast('تم حذف الالتزام بنجاح!');
            fetchDashboardData();
            updateObligationsTable();
        } else {
            showToast('خطأ: ' + result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

// دالة مساعدة لاختيار الفئة المخصصة للمصروفات
function handleExpenseCategoryChange() {
    const category = document.getElementById('expense-category').value;
    const customCategory = document.getElementById('custom-expense-category');
    const categoryPreview = document.getElementById('expense-category-preview');

    if (category === 'other') {
        customCategory.classList.add('active');
        categoryPreview.textContent = 'ستظهر الفئة المخصصة هنا عند الإضافة';
        categoryPreview.style.display = 'block';
    } else {
        customCategory.classList.remove('active');
        categoryPreview.style.display = 'none';
    }
}

// دالة مساعدة لاختيار الفئة المخصصة للالتزامات
function handleObligationCategoryChange() {
    const category = document.getElementById('obligation-category').value;
    const customCategory = document.getElementById('custom-obligation-category');
    const categoryPreview = document.getElementById('obligation-category-preview');

    if (category === 'other') {
        customCategory.classList.add('active');
        categoryPreview.textContent = 'ستظهر الفئة المخصصة هنا عند الإضافة';
        categoryPreview.style.display = 'block';
    } else {
        customCategory.classList.remove('active');
        categoryPreview.style.display = 'none';
    }
}

// دالة تحميل الفئات المحفوظة من localStorage وتحديث الـ dropdowns
function loadCustomCategories() {
    try {
        const saved = JSON.parse(localStorage.getItem('customCategories') || '[]');
        const expenseSelect = document.getElementById('expense-category');
        const obligationSelect = document.getElementById('obligation-category');

        // إزالة الخيارات المضافة سابقاً (ما عدا الخيارات الأساسية)
        const baseExpenseOptions = ['food', 'transport', 'shopping', 'entertainment', 'utilities', 'housing', 'other'];
        const baseObligationOptions = ['bills', 'loans', 'rent', 'insurance', 'misc', 'other'];

        // تنظيف expense select
        for (let i = expenseSelect.options.length - 1; i >= 0; i--) {
            if (!baseExpenseOptions.includes(expenseSelect.options[i].value)) {
                expenseSelect.remove(i);
            }
        }

        // تنظيف obligation select
        for (let i = obligationSelect.options.length - 1; i >= 0; i--) {
            if (!baseObligationOptions.includes(obligationSelect.options[i].value)) {
                obligationSelect.remove(i);
            }
        }

        // إضافة الفئات المحفوظة
        saved.forEach(cat => {
            // للمصروفات
            const expOpt = document.createElement('option');
            expOpt.value = cat;
            expOpt.textContent = cat;
            expenseSelect.insertBefore(expOpt, expenseSelect.querySelector('option[value="other"]'));

            // للالتزامات
            const oblOpt = document.createElement('option');
            oblOpt.value = cat;
            oblOpt.textContent = cat;
            obligationSelect.insertBefore(oblOpt, obligationSelect.querySelector('option[value="other"]'));
        });
    } catch (e) {
        console.error('Error loading custom categories:', e);
    }
}

// دالة حفظ فئة جديدة في localStorage
function saveCustomCategory(category, amount) {
    // التحقق من المبلغ قبل الحفظ
    if (amount !== undefined && (isNaN(amount) || amount <= 0)) {
        return false; // عدم الحفظ إذا المبلغ غير صالح
    }
    try {
        const saved = JSON.parse(localStorage.getItem('customCategories') || '[]');
        if (!saved.includes(category)) {
            saved.push(category);
            localStorage.setItem('customCategories', JSON.stringify(saved));
            loadCustomCategories(); // تحديث الـ dropdowns فوراً
        }
    } catch (e) {
        console.error('Error saving custom category:', e);
    }
    return true;
}

// دالة إضافة المصروف مع دعم الفئة المخصصة
async function addExpense() {
    const amount = parseFloat(document.getElementById('expense-amount').value);
    let category = document.getElementById('expense-category').value;
    const desc = document.getElementById('expense-desc').value;
    const date = getLocalDateString();

    // التحقق من المبلغ أولاً
    if (isNaN(amount) || amount <= 0) {
        showToast('يرجى إدخال مبلغ صحيح', true);
        return;
    }

    if (category === 'other') {
        const customInput = document.getElementById('custom-expense-input').value;
        if (!customInput) {
            showToast('يرجى إدخال الفئة المخصصة', true);
            return;
        }
        category = customInput;
        // حفظ الفئة المخصصة للاستخدام المستقبلي (بعد التحقق من المبلغ)
        saveCustomCategory(category, amount);
    }

    try {
        const response = await finFetch('/api/transactions', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                type: 'Expense',
                category: category,
                amount: amount,
                description: desc,
                date: date
            })
        });

        const result = await response.json();
        if (result.status === 'success') {
            document.getElementById('expense-amount').value = '';
            document.getElementById('expense-desc').value = '';
            document.getElementById('custom-expense-input').value = '';
            const customCategoryDiv = document.getElementById('custom-expense-category');
            if (customCategoryDiv) customCategoryDiv.classList.remove('active');
            showToast('تم إضافة المصروف بنجاح!');
            fetchDashboardData();
            updateRecentTransactions();
        } else {
            showToast('خطأ: ' + result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

// دالة إضافة الالتزام مع دعم الفئة المخصصة
async function addObligation() {
    const amount = parseFloat(document.getElementById('obligation-amount').value);
    let category = document.getElementById('obligation-category').value;
    const dueDate = document.getElementById('obligation-due-date').value;
    const desc = document.getElementById('obligation-desc').value;

    // التحقق من المبلغ أولاً
    if (isNaN(amount) || amount <= 0) {
        showToast('يرجى إدخال مبلغ صحيح', true);
        return;
    }

    if (category === 'other') {
        const customInput = document.getElementById('custom-obligation-input').value;
        if (!customInput) {
            showToast('يرجى إدخال الفئة المخصصة', true);
            return;
        }
        category = customInput;
        // حفظ الفئة المخصصة للاستخدام المستقبلي (بعد التحقق من المبلغ)
        saveCustomCategory(category, amount);
    }

    if (!dueDate) {
        showToast('يرجى اختيار تاريخ الاستحقاق', true);
        return;
    }

    try {
        const response = await finFetch('/api/obligations', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                category: category,
                amount: amount,
                due_date: dueDate,
                description: desc
            })
        });

        const result = await response.json();
        if (result.status === 'success') {
            document.getElementById('obligation-amount').value = '';
            document.getElementById('obligation-due-date').value = '';
            document.getElementById('obligation-desc').value = '';
            document.getElementById('custom-obligation-input').value = '';
            const customCategoryDiv = document.getElementById('custom-obligation-category');
            if (customCategoryDiv) customCategoryDiv.classList.remove('active');
            showToast('تم إضافة الالتزام بنجاح!');
            fetchDashboardData();
            updateObligationsTable();
        } else {
            showToast('خطأ: ' + result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

// دالة تحديث حالة الدفع للالتزامات
async function toggleObligationPaidStatus(obligationId, isPaid) {
    try {
        const response = await finFetch(`/api/obligations/${obligationId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ paid: isPaid })
        });

        const result = await response.json();
        if (result.status === 'success') {
            fetchDashboardData();
            updateObligationsTable();
        } else {
            showToast('خطأ: ' + result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

async function addIncome() {
    const amount = parseFloat(document.getElementById('income-amount').value);
    const source = document.getElementById('income-source').value;
    const date = getLocalDateString();

    if (isNaN(amount) || amount <= 0) {
        showToast('يرجى إدخال مبلغ صحيح', true);
        return;
    }

    try {
        const response = await finFetch('/api/transactions', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                type: 'Income',
                category: source,
                amount: amount,
                description: 'مصدر دخل',
                date: date
            })
        });

        const result = await response.json();
        if (result.status === 'success') {
            document.getElementById('income-amount').value = '';
            showToast('تم إضافة الدخل بنجاح!');
            fetchDashboardData();
            updateRecentTransactions();
        } else {
            showToast('خطأ: ' + result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

// تصفير قسم واحد بس: income / expenses / obligations
async function resetData(scope) {
    const names = { income: 'الدخل', expenses: 'المصروفات', obligations: 'الالتزامات' };
    if (!(await confirmAsk(`هتتمسح كل بيانات ${names[scope]} بس. متأكد؟`))) return;
    try {
        const response = await finFetch('/api/reset', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ scope })
        });

        const result = await response.json();
        if (result.status === 'success') {
            await fetchDashboardData();
            showToast(result.message);
        } else {
            showToast('خطأ: ' + result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

// التبويبات
document.querySelectorAll('.tab').forEach(tab => {
    tab.addEventListener('click', () => {
        // إزالة active من كل التبويبات
        document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

        // إضافة active للتبويب المختار
        tab.classList.add('active');
        document.getElementById(`tab-${tab.dataset.tab}`).classList.add('active');
    });
});

// أسماء الفئات بالعربي
const CATEGORY_LABELS = {
    ar: {
        food: 'طعام', transport: 'مواصلات', shopping: 'تسوق', entertainment: 'ترفيه',
        utilities: 'فواتير', housing: 'سكن', bills: 'فواتير', loans: 'قروض',
        rent: 'إيجار', insurance: 'تأمين', misc: 'متفرقات', other: 'أخرى', salary: 'راتب', freelance: 'عمل حر', investment: 'استثمار', debt: 'ديون وأقساط', health: 'صحة', education: 'تعليم', subscriptions: 'اشتراكات', gifts: 'هدايا'
    },
    en: {
        food: 'Food', transport: 'Transport', shopping: 'Shopping', entertainment: 'Entertainment',
        utilities: 'Utilities', housing: 'Housing', bills: 'Bills', loans: 'Loans',
        rent: 'Rent', insurance: 'Insurance', misc: 'Misc', other: 'Other', debt: 'Debt', health: 'Health', education: 'Education', salary: 'Salary', freelance: 'Freelance', investment: 'Investment'
    }
};
const MONTH_NAMES = {
    ar: ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'],
    en: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
};
const STATUS_LABELS = {
    ar: { overdue: 'متأخر', 'due-soon': 'مستحق قريباً', upcoming: 'قادم', paid: 'مدفوع' },
    en: { overdue: 'Overdue', 'due-soon': 'Due Soon', upcoming: 'Upcoming', paid: 'Paid' }
};
// category colours: validated palette slots, fixed order (series())

function catLabel(key) { return CATEGORY_LABELS[currentLang][key] || key; }
function monthLabel(idx) { return MONTH_NAMES[currentLang][idx] || ''; }
function statusLabel(key) { return STATUS_LABELS[currentLang][key] || key; }

// جلب التحليلات والتوقعات وتحديث التبويبين
async function fetchAnalytics() {
    try {
        const response = await finFetch('/api/analytics');
        const a = await response.json();

        // توزيع الفئات
        if (categoryChart) {
            // fixed palette has 8 slots: the 8th and later categories fold into "other"
            if (a.categories.length > 8) {
                const rest = a.categories.slice(7).reduce((t, c) => t + c.amount, 0);
                a.categories = a.categories.slice(0, 7).concat([{ category: 'other', amount: Math.round(rest * 100) / 100 }]);
            }
            categoryChart.data.labels = a.categories.map(c => catLabel(c.category));
            categoryChart.data.datasets[0].data = a.categories.map(c => c.amount);
            categoryChart.data.datasets[0].backgroundColor = a.categories.map((c, i) => series()[i % series().length]);
            categoryChart.update();
        }
        if (homeCategoryChart) {
            homeCategoryChart.data.labels = a.categories.map(c => catLabel(c.category));
            homeCategoryChart.data.datasets[0].data = a.categories.map(c => c.amount);
            homeCategoryChart.data.datasets[0].backgroundColor = a.categories.map((c, i) => series()[i % series().length]);
            homeCategoryChart.update();
        }

        // اتجاه آخر 6 شهور
        if (trendChart) {
            trendChart.data.labels = a.trend.map(t => monthLabel(parseInt(t.month.slice(5, 7), 10) - 1));
            trendChart.data.datasets = [
                { label: t('analytics-income-title'), data: a.trend.map(t => t.income), borderColor: series()[0], backgroundColor: series()[0], borderWidth: 2, pointRadius: 3, tension: 0.3 },
                { label: t('analytics-expense-title'), data: a.trend.map(t => t.expense), borderColor: series()[1], backgroundColor: series()[1], borderWidth: 2, pointRadius: 3, tension: 0.3 }
            ];
            trendChart.update();
        }

        // التوقعات
        const p = a.prediction;
        userData.predicted = p.projected_expense;
        userData.riskLevel = p.risk_level;

        const savingsEl = document.getElementById('predicted-savings');
        if (savingsEl) savingsEl.textContent = `ج.م ${p.predicted_savings.toLocaleString('en-US')}`;
        const noteEl = document.getElementById('predicted-savings-note');
        if (noteEl) noteEl.textContent = p.income > 0 ? `نسبة ${p.savings_percent}% من الدخل` : 'سجّل دخل عشان نحسب النسبة';

        if (predictionChart) {
            predictionChart.data.datasets[0].data = [p.spent_so_far, p.projected_expense];
            predictionChart.update();
        }

        // التوصيات
        const box = document.getElementById('ai-suggestions');
        if (box) {
            box.innerHTML = a.suggestions.map(sg => {
                let detail = sg.detail;
                if (sg.key) detail = detail.replace(sg.key, catLabel(sg.key));
                return `<div class="suggestion-item">
                            <span class="suggestion-name">${escapeHtml(sg.name)}</span>
                            <span class="suggestion-price">${escapeHtml(detail)}</span>
                        </div>`;
            }).join('') || `<div class="suggestion-item"><span class="suggestion-name">لا توجد توصيات بعد</span></div>`;
        }
    } catch (error) {
        console.error('خطأ في جلب التحليلات:', error);
    }
}

// رسم الرسوم البيانية للتبويبات التانية
function initOtherCharts() {
    // توزيع الفئات - بيانات فارغة بالأساس
    const catCtx = document.getElementById('categoryChart').getContext('2d');
    categoryChart = new Chart(catCtx, {
        type: 'doughnut',
        data: {
            labels: [],
            datasets: [{
                data: [],
                backgroundColor: series().slice(0, 6), borderColor: getComputedStyle(document.body).getPropertyValue('--surface').trim(), borderWidth: 2
            }]
        },
        options: {
            responsive: true,
            plugins: { legend: { display: true, position: 'bottom' } }
        }
    });

    // توزيع الفئات في الرئيسية
    homeCategoryChart = new Chart(document.getElementById('homeCategoryChart').getContext('2d'), {
        type: 'doughnut',
        data: { labels: [], datasets: [{ data: [], backgroundColor: series().slice(0, 6), borderColor: getComputedStyle(document.body).getPropertyValue('--surface').trim(), borderWidth: 2 }] },
        options: { responsive: true, plugins: { legend: { display: true, position: 'bottom' } } }
    });

    // الاتجاه الزمني - بيانات فارغة بالأساس
    const trendCtx = document.getElementById('trendChart').getContext('2d');
    trendChart = new Chart(trendCtx, {
        type: 'line',
        data: {
            labels: [],
            datasets: []
        },
        options: {
            responsive: true,
            plugins: { legend: { display: true, position: 'top' } },
            scales: { y: { beginAtZero: true } }
        }
    });

    // التوقعات - بيانات فارغة بالأساس
    const predCtx = document.getElementById('predictionChart').getContext('2d');
    predictionChart = new Chart(predCtx, {
        type: 'bar',
        data: {
            labels: ['الفعلي حتى الآن', 'المتوقع آخر الشهر'],
            datasets: [{
                label: 'المصروف (ج.م)',
                data: [0, 0],
                backgroundColor: [series()[0], series()[1]], borderRadius: 4, maxBarThickness: 48,
                borderRadius: 5
            }]
        },
        options: {
            responsive: true,
            plugins: { legend: { display: false } },
            scales: { y: { beginAtZero: true } }
        }
    });

    // اقتراحات فارغة
    document.getElementById('ai-suggestions').innerHTML = `
        <div class="suggestion-item">
            <span class="suggestion-name">لا توجد توصيات بعد</span>
            <span class="suggestion-price">أضف بيانات لبدء التوقعات</span>
        </div>
    `;
}

// ===== أهداف الادخار =====
let savingsGoals = [];
let editingGoalId = null;

function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, c => (
        { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
}

// دالة للحصول على التاريخ المحلي بصيغة YYYY-MM-DD (بدلاً من UTC toISOString)
function getLocalDateString() {
    const now = new Date();
    const year = now.getFullYear();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}

// ===== نظام الترجمة =====
const translations = {
    ar: {
        // Header
        'header-subtitle': 'لوحة التحكم المالية الشخصية',
        // Tabs
        'tab-dashboard': 'الرئيسية',
        'tab-income': 'الدخل',
        'tab-expenses': 'المصروفات',
        'tab-obligations': 'الالتزامات',
        'tab-analytics': 'التحليلات',
        'tab-predictions': 'التوقعات',
        'tab-savings': 'الادخار',
        // Dashboard cards
        'summary-income-title': 'إجمالي الدخل هذا الشهر',
        'summary-expense-title': 'إجمالي المصروفات',
        'summary-savings-title': 'الادخار المحتمل',
        'obligations-summary-title': 'الالتزامات القادمة',
        'recent-transactions-title': 'آخر المعاملات',
        // Income tab
        'income-title': 'إضافة دخل جديد',
        'income-amount-label': 'المبلغ (ج.م)',
        'income-source-label': 'المصدر',
        'income-source-salary': 'راتب',
        'income-source-freelance': 'عمل حر',
        'income-source-investments': 'استثمارات',
        'income-source-other': 'أخرى',
        'income-add-btn': 'إضافة الدخل',
        'income-table-title': 'مصادر الدخل',
        'income-table-source': 'المصدر',
        'income-table-amount': 'المبلغ',
        'income-table-desc': 'الوصف',
        'income-table-date': 'التاريخ',
        'income-table-delete': 'حذف',
        // Expenses tab
        'expense-title': 'إضافة مصروف جديد',
        'expense-amount-label': 'المبلغ (ج.م)',
        'expense-category-label': 'الفئة',
        'expense-category-food': 'طعام',
        'expense-category-transport': 'مواصلات',
        'expense-category-shopping': 'تسوق',
        'expense-category-entertainment': 'ترفيه',
        'expense-category-utilities': 'فواتير',
        'expense-category-housing': 'سكن',
        'expense-category-other': 'أخرى',
        'expense-custom-placeholder': 'أدخل الفئة المخصصة',
        'expense-desc-label': 'الوصف',
        'expense-desc-placeholder': 'مثال: فاتورة كهرباء',
        'expense-add-btn': 'إضافة المصروف',
        'expense-table-title': 'آخر المصروفات',
        'expense-table-category': 'الفئة',
        'expense-table-amount': 'المبلغ',
        'expense-table-desc': 'الوصف',
        'expense-table-date': 'التاريخ',
        'expense-table-delete': 'حذف',
        'expense-reset-btn': 'تصفير المصروفات',
        // Obligations tab
        'obligation-title': 'إضافة التزام جديد',
        'obligation-amount-label': 'المبلغ (ج.م)',
        'obligation-category-label': 'الفئة',
        'obligation-category-bills': 'فواتير',
        'obligation-category-loans': 'قروض',
        'obligation-category-rent': 'إيجار',
        'obligation-category-insurance': 'تأمين',
        'obligation-category-misc': 'متفرقات',
        'obligation-category-other': 'أخرى',
        'obligation-custom-placeholder': 'أدخل الفئة المخصصة',
        'obligation-due-date-label': 'تاريخ الاستحقاق',
        'obligation-desc-label': 'الوصف',
        'obligation-desc-placeholder': 'مثال: قرض السيارة',
        'obligation-add-btn': 'إضافة الالتزام',
        'obligation-table-title': 'الالتزامات',
        'obligation-table-category': 'الفئة',
        'obligation-table-amount': 'المبلغ',
        'obligation-table-due': 'تاريخ الاستحقاق',
        'obligation-table-desc': 'الوصف',
        'obligation-table-status': 'الحالة',
        'obligation-reset-btn': 'تصفير الالتزامات',
        // Analytics tab
        'analytics-title': 'التحليلات والتوقعات',
        'analytics-income-title': 'الدخل',
        'analytics-expense-title': 'المصروفات',
        'analytics-savings-title': 'الادخار',
        'analytics-category-chart-title': 'توزيع المصروفات حسب الفئة',
        'analytics-trend-chart-title': 'اتجاه آخر 6 شهور',
        'analytics-prediction-title': 'التوقعات',
        'analytics-spent-so-far': 'المصروف حتى الآن',
        'analytics-projected': 'المتوقع آخر الشهر',
        'analytics-income': 'الدخل',
        'analytics-risk-level': 'مستوى الخطر',
        'analytics-predicted-savings': 'الادخار المتوقع',
        'analytics-suggestions-title': 'توصيات ذكية',
        // Predictions tab
        'predicted-expense-title': 'المصروف المتوقع آخر الشهر',
        'predicted-expense-note': 'تقدير من معدل صرفك اليومي + الالتزامات',
        'risk-level-title': 'مستوى الخطر المتوقع',
        'risk-level-note': 'احتمالية تجاوز الميزانية',
        'predicted-savings-title': 'الادخار المتوقع',
        'predicted-savings-note': 'الدخل - المصروف المتوقع',
        'prediction-chart-title': 'المصروف الفعلي مقابل المتوقع',
        'suggestions-title': 'توصيات',
        // Savings tab
        'savings-title': 'أهداف الادخار',
        'sg-manage-link': 'إدارة الأهداف',
        'sg-name-label': 'اسم الهدف',
        'sg-name-placeholder': 'مثال: سيارة جديدة',
        'sg-target-label': 'المبلغ المستهدف (ج.م)',
        'sg-current-label': 'المبلغ الحالي (ج.م)',
        'sg-deadline-label': 'الموعد المستهدف (اختياري)',
        'sg-add-btn': 'إضافة الهدف',
        'sg-no-goals': 'لسه مفيش أهداف ادخار. أضف أول هدف من النموذج اللي فوق.',
        // Status labels
        'status-overdue': 'متأخر',
        'status-due-soon': 'مستحق قريباً',
        'status-upcoming': 'قادم',
        'status-paid': 'مدفوع',
        // Buttons
        'reset-income-btn': 'تصفير الدخل',
        'reset-expenses-btn': 'تصفير المصروفات',
        'reset-obligations-btn': 'تصفير الالتزامات',
        'delete-confirm': 'هل أنت متأكد من حذف هذه المعاملة؟',
        'delete-obligation-confirm': 'هل أنت متأكد من حذف هذا الالتزام؟',
        'delete-goal-confirm': 'هل أنت متأكد من حذف هدف "',
        'delete-goal-confirm2': '"؟',
        // Toast messages
        'toast-expense-added': 'تم إضافة المصروف بنجاح!',
        'toast-income-added': 'تم إضافة الدخل بنجاح!',
        'toast-obligation-added': 'تم إضافة الالتزام بنجاح!',
        'toast-transaction-deleted': 'تم حذف المعاملة بنجاح!',
        'toast-obligation-deleted': 'تم حذف الالتزام بنجاح!',
        'toast-goal-added': 'تم إضافة الهدف بنجاح!',
        'toast-goal-updated': 'تم تحديث الهدف بنجاح!',
        'toast-goal-deleted': 'تم حذف الهدف!',
        'toast-invalid-amount': 'يرجى إدخال مبلغ صحيح',
        'toast-custom-category': 'يرجى إدخال الفئة المخصصة',
        'toast-due-date': 'يرجى اختيار تاريخ الاستحقاق',
        'toast-server-error': 'حدث خطأ في الاتصال بالسيرفر',
        // Language toggle
        'lang-arabic': 'العربية',
        'lang-english': 'English',
    },
    en: {
        // Header
        'header-subtitle': 'Personal Finance Dashboard',
        // Tabs
        'tab-dashboard': 'Dashboard',
        'tab-income': 'Income',
        'tab-expenses': 'Expenses',
        'tab-obligations': 'Obligations',
        'tab-analytics': 'Analytics',
        'tab-predictions': 'Predictions',
        'tab-savings': 'Savings',
        // Dashboard cards
        'summary-income-title': 'Total Income This Month',
        'summary-expense-title': 'Total Expenses',
        'summary-savings-title': 'Potential Savings',
        'obligations-summary-title': 'Upcoming Obligations',
        'recent-transactions-title': 'Recent Transactions',
        // Income tab
        'income-title': 'Add New Income',
        'income-amount-label': 'Amount (EGP)',
        'income-source-label': 'Source',
        'income-source-salary': 'Salary',
        'income-source-freelance': 'Freelance',
        'income-source-investments': 'Investments',
        'income-source-other': 'Other',
        'income-add-btn': 'Add Income',
        'income-table-title': 'Income Sources',
        'income-table-source': 'Source',
        'income-table-amount': 'Amount',
        'income-table-desc': 'Description',
        'income-table-date': 'Date',
        'income-table-delete': 'Delete',
        // Expenses tab
        'expense-title': 'Add New Expense',
        'expense-amount-label': 'Amount (EGP)',
        'expense-category-label': 'Category',
        'expense-category-food': 'Food',
        'expense-category-transport': 'Transport',
        'expense-category-shopping': 'Shopping',
        'expense-category-entertainment': 'Entertainment',
        'expense-category-utilities': 'Utilities',
        'expense-category-housing': 'Housing',
        'expense-category-other': 'Other',
        'expense-custom-placeholder': 'Enter custom category',
        'expense-desc-label': 'Description',
        'expense-desc-placeholder': 'e.g. Electricity bill',
        'expense-add-btn': 'Add Expense',
        'expense-table-title': 'Recent Expenses',
        'expense-table-category': 'Category',
        'expense-table-amount': 'Amount',
        'expense-table-desc': 'Description',
        'expense-table-date': 'Date',
        'expense-table-delete': 'Delete',
        'expense-reset-btn': 'Reset Expenses',
        // Obligations tab
        'obligation-title': 'Add New Obligation',
        'obligation-amount-label': 'Amount (EGP)',
        'obligation-category-label': 'Category',
        'obligation-category-bills': 'Bills',
        'obligation-category-loans': 'Loans',
        'obligation-category-rent': 'Rent',
        'obligation-category-insurance': 'Insurance',
        'obligation-category-misc': 'Misc',
        'obligation-category-other': 'Other',
        'obligation-custom-placeholder': 'Enter custom category',
        'obligation-due-date-label': 'Due Date',
        'obligation-desc-label': 'Description',
        'obligation-desc-placeholder': 'e.g. Car loan',
        'obligation-add-btn': 'Add Obligation',
        'obligation-table-title': 'Obligations',
        'obligation-table-category': 'Category',
        'obligation-table-amount': 'Amount',
        'obligation-table-due': 'Due Date',
        'obligation-table-desc': 'Description',
        'obligation-table-status': 'Status',
        'obligation-reset-btn': 'Reset Obligations',
        // Analytics tab
        'analytics-title': 'Analytics & Predictions',
        'analytics-income-title': 'Income',
        'analytics-expense-title': 'Expenses',
        'analytics-savings-title': 'Savings',
        'analytics-category-chart-title': 'Expense Distribution by Category',
        'analytics-trend-chart-title': 'Last 6 Months Trend',
        'analytics-prediction-title': 'Predictions',
        'analytics-spent-so-far': 'Spent So Far',
        'analytics-projected': 'Projected End of Month',
        'analytics-income': 'Income',
        'analytics-risk-level': 'Risk Level',
        'analytics-predicted-savings': 'Predicted Savings',
        'analytics-suggestions-title': 'Smart Suggestions',
        // Predictions tab
        'predicted-expense-title': 'Projected End-of-Month Expense',
        'predicted-expense-note': 'Estimate from daily spend rate + obligations',
        'risk-level-title': 'Expected Risk Level',
        'risk-level-note': 'Probability of exceeding budget',
        'predicted-savings-title': 'Expected Savings',
        'predicted-savings-note': 'Income - projected expense',
        'prediction-chart-title': 'Actual vs Projected Expense',
        'suggestions-title': 'Suggestions',
        // Savings tab
        'savings-title': 'Savings Goals',
        'sg-manage-link': 'Manage Goals',
        'sg-name-label': 'Goal Name',
        'sg-name-placeholder': 'e.g. New Car',
        'sg-target-label': 'Target Amount (EGP)',
        'sg-current-label': 'Current Amount (EGP)',
        'sg-deadline-label': 'Target Date (Optional)',
        'sg-add-btn': 'Add Goal',
        'sg-no-goals': 'No savings goals yet. Add your first goal above.',
        // Status labels
        'status-overdue': 'Overdue',
        'status-due-soon': 'Due Soon',
        'status-upcoming': 'Upcoming',
        'status-paid': 'Paid',
        // Buttons
        'reset-income-btn': 'Reset Income',
        'reset-expenses-btn': 'Reset Expenses',
        'reset-obligations-btn': 'Reset Obligations',
        'delete-confirm': 'Are you sure you want to delete this transaction?',
        'delete-obligation-confirm': 'Are you sure you want to delete this obligation?',
        'delete-goal-confirm': 'Are you sure you want to delete goal "',
        'delete-goal-confirm2': '"?',
        // Toast messages
        'toast-expense-added': 'Expense added successfully!',
        'toast-income-added': 'Income added successfully!',
        'toast-obligation-added': 'Obligation added successfully!',
        'toast-transaction-deleted': 'Transaction deleted successfully!',
        'toast-obligation-deleted': 'Obligation deleted successfully!',
        'toast-goal-added': 'Goal added successfully!',
        'toast-goal-updated': 'Goal updated successfully!',
        'toast-goal-deleted': 'Goal deleted!',
        'toast-invalid-amount': 'Please enter a valid amount',
        'toast-custom-category': 'Please enter a custom category',
        'toast-due-date': 'Please select a due date',
        'toast-server-error': 'Server connection error',
        // Language toggle
        'lang-arabic': 'العربية',
        'lang-english': 'English',
    }
};

let currentLang = localStorage.getItem('app-lang') || 'ar';

function t(key) {
    return translations[currentLang][key] || key;
}

function applyLanguage(lang) {
    currentLang = lang;
    localStorage.setItem('app-lang', lang);
    finRoot.lang = lang;
    finRoot.dir = lang === 'ar' ? 'rtl' : 'ltr';

    // Update all elements with data-i18n attribute
    document.querySelectorAll('[data-i18n]').forEach(el => {
        const key = el.getAttribute('data-i18n');
        if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT') {
            if (el.placeholder !== undefined) {
                el.placeholder = t(key);
            } else {
                el.textContent = t(key);
            }
        } else if (el.tagName === 'OPTION') {
            el.textContent = t(key);
        } else {
            el.textContent = t(key);
        }
    });

    // Update language toggle button
    const flagEl = document.getElementById('lang-flag');
    const textEl = document.getElementById('lang-text');
    if (flagEl && textEl) {
        if (lang === 'ar') {
            flagEl.textContent = 'EN';
            textEl.textContent = t('lang-arabic');
        } else {
            flagEl.textContent = 'ع';
            textEl.textContent = t('lang-english');
        }
    }

    // Update key static elements by ID
    const staticElements = {
        'header-subtitle': 'header-subtitle',
        'summary-income-title': 'summary-income-title',
        'summary-expense-title': 'summary-expense-title',
        'summary-savings-title': 'summary-savings-title',
        'income-title': 'income-title',
        'expense-title': 'expense-title',
        'obligation-title': 'obligation-title',
        'analytics-income-title': 'analytics-income-title',
        'analytics-expense-title': 'analytics-expense-title',
        'analytics-savings-title': 'analytics-savings-title',
        'analytics-category-chart-title': 'analytics-category-chart-title',
        'analytics-trend-chart-title': 'analytics-trend-chart-title',
        'analytics-prediction-title': 'analytics-prediction-title',
        'predicted-expense-title': 'predicted-expense-title',
        'risk-level-title': 'risk-level-title',
        'predicted-savings-title': 'predicted-savings-title',
        'sg-name-label': 'sg-name-label',
        'sg-target-label': 'sg-target-label',
        'sg-current-label': 'sg-current-label',
        'sg-deadline-label': 'sg-deadline-label',
        'savings-title': 'savings-title',
    };

    Object.entries(staticElements).forEach(([id, key]) => {
        const el = document.getElementById(id);
        if (el) el.textContent = t(key);
    });

    // Update tab buttons
    document.querySelectorAll('.tab[data-i18n]').forEach(tab => {
        tab.textContent = t(tab.getAttribute('data-i18n'));
    });

    // Update reset buttons text
    const resetButtons = {
        'reset-income-btn': 'reset-income-btn',
        'reset-expenses-btn': 'reset-expenses-btn',
        'reset-obligations-btn': 'reset-obligations-btn',
    };
    Object.entries(resetButtons).forEach(([id, key]) => {
        const el = document.getElementById(id);
        if (el) el.textContent = t(key);
    });

    // Update select options
    document.querySelectorAll('select option[data-i18n]').forEach(opt => {
        opt.textContent = t(opt.getAttribute('data-i18n'));
    });

    // Update dynamic content that uses catLabel
    if (typeof fetchDashboardData === 'function') {
        fetchDashboardData();
    }
    if (typeof loadSavingsGoals === 'function') {
        loadSavingsGoals();
    }
}

function toggleLanguage() {
    const newLang = currentLang === 'ar' ? 'en' : 'ar';
    applyLanguage(newLang);
}

// Initialize language on load
document.addEventListener('DOMContentLoaded', () => {
    applyLanguage(currentLang);
});

function fmtMoney(n) {
    return (Number(n) || 0).toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function goalPercent(g) {
    const target = Number(g.target_amount) || 0;
    if (target <= 0) return 0;
    return Math.min(100, Math.floor(((Number(g.current_amount) || 0) / target) * 100));
}

function isGoalDone(g) {
    return Number(g.target_amount) > 0 && Number(g.current_amount) >= Number(g.target_amount);
}

function showToast(message, isError) {
    GlowUp.toast(message, isError ? 'error' : '');
}

function fmtDate(iso) {
    const d = new Date(iso + 'T00:00:00');
    if (isNaN(d)) return iso;
    try {
        return d.toLocaleDateString('ar-EG-u-nu-latn', { day: 'numeric', month: 'long', year: 'numeric' });
    } catch (e) {
        return iso;
    }
}

function goalDeadlineHtml(g) {
    if (!g.deadline) return '<div class="sg-deadline-wrap"><span>بدون موعد محدد</span></div>';
    const due = new Date(g.deadline + 'T00:00:00');
    let note = '';
    let late = false;
    if (!isNaN(due) && !isGoalDone(g)) {
        const today = new Date();
        today.setHours(0, 0, 0, 0);
        const days = Math.round((due - today) / 86400000);
        if (days < 0) { note = 'انتهى الموعد'; late = true; }
        else if (days === 0) { note = 'الموعد النهاردة'; }
        else { note = `باقي ${days} يوم`; }
    }
    return `<div class="sg-deadline-wrap">
                <span>الموعد: ${escapeHtml(fmtDate(g.deadline))}</span>
                ${note ? `<span class="note${late ? ' late' : ''}">${note}</span>` : ''}
            </div>`;
}

// عدد الشهور الباقية لحد الموعد (بيتقرب لفوق، أقل حاجة شهر)
function monthsUntil(deadlineIso) {
    const due = new Date(deadlineIso + 'T00:00:00');
    if (isNaN(due)) return null;
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const days = Math.round((due - today) / 86400000);
    if (days <= 0) return 0;
    return Math.max(1, Math.ceil(days / 30.4375));
}

// خطة الادخار: كام لازم يدخر كل شهر عشان يوصل للهدف
function goalPlan(g) {
    const remaining = Math.max(0, (Number(g.target_amount) || 0) - (Number(g.current_amount) || 0));
    if (remaining <= 0) return null;
    if (g.deadline) {
        const months = monthsUntil(g.deadline);
        if (months === null) return null;
        if (months === 0) return { kind: 'late', remaining };
        return { kind: 'deadline', remaining, months, monthly: remaining / months };
    }
    return { kind: 'options', remaining, options: [6, 12, 24].map(m => ({ months: m, monthly: remaining / m })) };
}

function monthsLabel(m) {
    if (m === 1) return 'شهر';
    if (m === 2) return 'شهرين';
    if (m <= 10) return m + ' شهور';
    return m + ' شهر';
}

function goalPlanHtml(g) {
    const plan = goalPlan(g);
    if (!plan) return '';
    if (plan.kind === 'late') {
        return `<div class="sg-plan late">
                    <span class="sg-plan-title">الموعد عدّى</span>
                    <span class="sg-plan-main">لسه ناقص <strong>${fmtMoney(plan.remaining)} ج.م</strong></span>
                    <span class="sg-plan-sub">غيّر الموعد عشان نحسبلك مبلغ الادخار الشهري.</span>
                </div>`;
    }
    if (plan.kind === 'deadline') {
        return `<div class="sg-plan">
                    <span class="sg-plan-title">اقتراح الادخار</span>
                    <span class="sg-plan-main">ادخر <strong>${fmtMoney(Math.ceil(plan.monthly))} ج.م</strong> كل شهر</span>
                    <span class="sg-plan-sub">لمدة ${monthsLabel(plan.months)} لحد الموعد.</span>
                </div>`;
    }
    return `<div class="sg-plan">
                <span class="sg-plan-title">اقتراح الادخار (مفيش موعد محدد)</span>
                <div class="sg-plan-opts">
                    ${plan.options.map(o => `<div class="sg-plan-opt">لو في ${monthsLabel(o.months)}<strong>${fmtMoney(Math.ceil(o.monthly))} ج.م / شهر</strong></div>`).join('')}
                </div>
            </div>`;
}

async function loadSavingsGoals() {
    try {
        const response = await finFetch('/api/savings-goals');
        savingsGoals = await response.json();
        renderSavingsGoals();
        renderDashboardGoals();
    } catch (error) {
        console.error('خطأ في جلب أهداف الادخار:', error);
    }
}

// كارت الهدف في تبويب الادخار
function renderGoalCard(g) {
    const pct = goalPercent(g);
    const done = isGoalDone(g);
    const editing = editingGoalId === g.id;
    const remaining = Math.max(0, (Number(g.target_amount) || 0) - (Number(g.current_amount) || 0));
    const name = escapeHtml(g.name);

    const head = `
        <div class="sg-card-head">
            <h4 class="sg-card-name">${name}</h4>
            <span class="sg-pct">${done ? 'تم تحقيق الهدف' : pct + '%'}</span>
        </div>
        <div class="sg-bar" role="progressbar" aria-label="تقدم هدف ${name}"
             aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}">
            <div class="sg-fill" style="width: ${pct}%"></div>
        </div>`;

    if (editing) {
        return `
            <article class="sg-card editing${done ? ' done' : ''}" data-id="${g.id}">
                ${head}
                <div class="sg-edit-fields">
                    <div>
                        <label for="sg-edit-current">المبلغ الحالي (ج.م)</label>
                        <input type="number" id="sg-edit-current" min="0" step="any" value="${Number(g.current_amount) || 0}">
                    </div>
                    <div>
                        <label for="sg-edit-target">المبلغ المستهدف (ج.م)</label>
                        <input type="number" id="sg-edit-target" min="0" step="any" value="${Number(g.target_amount) || 0}">
                    </div>
                </div>
                <div class="sg-card-foot">
                    <div class="sg-actions">
                        <button type="button" class="sg-btn primary" data-action="save">حفظ</button>
                        <button type="button" class="sg-btn ghost" data-action="cancel">إلغاء</button>
                    </div>
                </div>
            </article>`;
    }

    return `
        <article class="sg-card${done ? ' done' : ''}" data-id="${g.id}">
            ${head}
            <div class="sg-figures">
                <div class="sg-figure current"><span class="sg-label">المبلغ الحالي</span><strong>${fmtMoney(g.current_amount)} ج.م</strong></div>
                <div class="sg-figure"><span class="sg-label">المبلغ المستهدف</span><strong>${fmtMoney(g.target_amount)} ج.م</strong></div>
            </div>
            ${done ? '' : `<div class="sg-remaining">المتبقي <strong>${fmtMoney(remaining)} ج.م</strong></div>`}
            ${done ? '' : goalPlanHtml(g)}
            <div class="sg-card-foot">
                ${goalDeadlineHtml(g)}
                <div class="sg-actions">
                    <button type="button" class="sg-btn ghost" data-action="edit">تعديل المبالغ</button>
                    <button type="button" class="sg-btn danger" data-action="delete">حذف</button>
                </div>
            </div>
        </article>`;
}

function renderSavingsGoals() {
    const container = document.getElementById('savings-goals-container');
    if (!container) return;
    if (savingsGoals.length === 0) {
        container.innerHTML = '<div class="table-container sg-empty"><p>لسه مفيش أهداف ادخار. أضف أول هدف من النموذج اللي فوق.</p></div>';
        return;
    }
    container.innerHTML = '<div class="sg-grid">' + savingsGoals.map(renderGoalCard).join('') + '</div>';
}

// ملخص الأهداف في الصفحة الرئيسية
function renderDashboardGoals() {
    const list = document.getElementById('dashboard-savings-list');
    if (!list) return;
    if (savingsGoals.length === 0) {
        list.innerHTML = `
            <div class="sg-empty">
                <p>لسه مفيش أهداف ادخار.</p>
                <button type="button" class="sg-btn primary" data-go-savings>أضف هدفك الأول</button>
            </div>`;
        return;
    }
    list.innerHTML = savingsGoals.map(g => {
        const pct = goalPercent(g);
        const done = isGoalDone(g);
        const name = escapeHtml(g.name);
        return `
            <div class="sg-row${done ? ' done' : ''}">
                <div class="sg-row-top">
                    <span class="sg-row-name">${name}</span>
                    <span class="sg-row-amounts">
                        <span class="now">${fmtMoney(g.current_amount)}</span><span class="of">من</span><span>${fmtMoney(g.target_amount)}</span> ج.م
                    </span>
                </div>
                <div class="sg-bar" role="progressbar" aria-label="تقدم هدف ${name}"
                     aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}">
                    <div class="sg-fill" style="width: ${pct}%"></div>
                </div>
                <span class="sg-row-pct">${done ? 'تم تحقيق الهدف' : pct + '% من الهدف'}</span>
                ${(() => { const pl = done ? null : goalPlan(g); return pl && pl.kind === 'deadline' ? `<span class="sg-row-plan">ادخر ${fmtMoney(Math.ceil(pl.monthly))} ج.م كل شهر</span>` : ''; })()}
            </div>`;
    }).join('');
}

function goToSavingsTab() {
    const tab = document.querySelector('.tab[data-tab="savings"]');
    if (tab) tab.click();
}

async function addSavingsGoal() {
    const name = document.getElementById('sg-name').value.trim();
    const target = parseFloat(document.getElementById('sg-target').value);
    const currentRaw = document.getElementById('sg-current').value;
    const current = currentRaw === '' ? 0 : parseFloat(currentRaw);
    const deadline = document.getElementById('sg-deadline').value;

    if (!name) { showToast('اكتب اسم الهدف الأول', true); return; }
    if (isNaN(target) || target <= 0) { showToast('المبلغ المستهدف لازم يكون أكبر من صفر', true); return; }
    if (isNaN(current) || current < 0) { showToast('المبلغ الحالي لازم يكون صفر أو أكبر', true); return; }

    try {
        const response = await finFetch('/api/savings-goals', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, target_amount: target, current_amount: current, deadline })
        });
        const result = await response.json();
        if (result.status === 'success') {
            ['sg-name', 'sg-target', 'sg-current', 'sg-deadline'].forEach(id => {
                document.getElementById(id).value = '';
            });
            showToast('تم إضافة الهدف');
            await loadSavingsGoals();
        } else {
            showToast(result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

async function saveGoalEdit(goalId) {
    const current = parseFloat(document.getElementById('sg-edit-current').value);
    const target = parseFloat(document.getElementById('sg-edit-target').value);
    if (isNaN(current) || current < 0) { showToast('المبلغ الحالي لازم يكون صفر أو أكبر', true); return; }
    if (isNaN(target) || target <= 0) { showToast('المبلغ المستهدف لازم يكون أكبر من صفر', true); return; }

    try {
        const response = await finFetch(`/api/savings-goals/${goalId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ current_amount: current, target_amount: target })
        });
        const result = await response.json();
        if (result.status === 'success') {
            editingGoalId = null;
            showToast('تم حفظ التعديل');
            await loadSavingsGoals();
        } else {
            showToast(result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

async function deleteSavingsGoal(goalId) {
    const goal = savingsGoals.find(g => g.id === goalId);
    if (!(await confirmAsk(`هل أنت متأكد من حذف هدف "${goal ? goal.name : ''}"؟`))) return;
    try {
        const response = await finFetch(`/api/savings-goals/${goalId}`, { method: 'DELETE' });
        const result = await response.json();
        if (result.status === 'success') {
            if (editingGoalId === goalId) editingGoalId = null;
            showToast('تم حذف الهدف');
            await loadSavingsGoals();
        } else {
            showToast(result.message, true);
        }
    } catch (error) {
        showToast('حدث خطأ في الاتصال بالسيرفر', true);
    }
}

(function initSavingsGoals() {
    const container = document.getElementById('savings-goals-container');
    container.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-action]');
        if (!btn) return;
        const card = btn.closest('[data-id]');
        const id = card ? Number(card.dataset.id) : null;
        switch (btn.dataset.action) {
            case 'edit':
                editingGoalId = id;
                renderSavingsGoals();
                const input = document.getElementById('sg-edit-current');
                if (input) { input.focus(); input.select(); }
                break;
            case 'cancel':
                editingGoalId = null;
                renderSavingsGoals();
                break;
            case 'save':
                saveGoalEdit(id);
                break;
            case 'delete':
                deleteSavingsGoal(id);
                break;
        }
    });
    // Enter = حفظ، Escape = إلغاء أثناء التعديل
    container.addEventListener('keydown', (e) => {
        if (editingGoalId === null || !e.target.matches('.sg-edit-fields input')) return;
        if (e.key === 'Enter') { e.preventDefault(); saveGoalEdit(editingGoalId); }
        if (e.key === 'Escape') { editingGoalId = null; renderSavingsGoals(); }
    });
    document.getElementById('sg-add-btn').addEventListener('click', addSavingsGoal);
    ['sg-name', 'sg-target', 'sg-current', 'sg-deadline'].forEach(id => {
        document.getElementById(id).addEventListener('keydown', (e) => {
            if (e.key === 'Enter') { e.preventDefault(); addSavingsGoal(); }
        });
    });
    document.getElementById('sg-manage-link').addEventListener('click', goToSavingsTab);
    document.getElementById('dashboard-savings-list').addEventListener('click', (e) => {
        if (e.target.closest('[data-go-savings]')) goToSavingsTab();
    });
})();

// GlowUp: open a tab from the address (#income, #expenses, #obligations, #analytics, #predictions, #savings)
function openTabFromHash() {
    const key = (location.hash || '').slice(1);
    const tab = key && document.querySelector(`.tab[data-tab="${key}"]`);
    if (tab) tab.click();
}
window.addEventListener('hashchange', openTabFromHash);
document.querySelectorAll('.tab').forEach(tab => tab.addEventListener('click', () => {
    history.replaceState(null, '', tab.dataset.tab === 'dashboard' ? location.pathname : '#' + tab.dataset.tab);
    document.querySelectorAll('.tab').forEach(t => t.setAttribute('aria-selected', t === tab ? 'true' : 'false'));
}));

// التشغيل الأولي
initOtherCharts();
openTabFromHash();
loadCustomCategories(); // تحميل الفئات المحفوظة من localStorage
fetchDashboardData(); // جلب البيانات الحقيقية من قاعدة البيانات
loadSavingsGoals(); // جلب أهداف الادخار