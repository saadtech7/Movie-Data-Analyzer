run:            ## run the full pipeline (clean -> analyze -> SQLite -> SQL)
	./run_pipeline.sh

dashboard:      ## open the Streamlit dashboard
	streamlit run dashboard.py

explore:        ## inspect data with Linux tools + sqlite3 CLI
	./explore.sh

cron:           ## schedule daily 02:00 run
	./install_cron.sh

cron-remove:    ## unschedule
	./install_cron.sh --remove

status:         ## last run status + latest log tail
	@cat logs/last_status; tail -n 5 $$(ls -t logs/run_*.log | head -1)

clean:          ## remove generated outputs (keeps the source CSV)
	rm -rf output logs backups .pipeline.lock

.PHONY: run dashboard explore cron cron-remove status clean
