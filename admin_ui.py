from flask import render_template, session


def install(app, core):
    @app.get('/admin')
    def admin_page():
        return render_template('admin.html', csrf=session['csrf'], config=core.settings())
