    /**
     * Copyright(c) 2020. ATSoft Co., Ltd. All sources are freely reusable.
     *
     * @brief   웹페이지에서 eDotXPressHtml Client API 호출하는 공통함수 구현
     * @detail  
     * @version 2026-11-19 v3.8.0.0
     */
     
    //**********************************************************************
    // BEGIN 점자 생성 함수
    //**********************************************************************
    // edotHtmlSvcURL은 서블릿이 설치된 WAS 또는 WAS와 연결된 Web 서버 호스트와 동일해야 한다.(대부분 direct로 WAS와 연결하지 않고 Web서버를 이용함) 
    // edotViewerURL은 Client JS 라이브러리가 설치된 호스트와 동일해야 한다.
    var edotHtmlSvcURL = document.location.protocol + "//" + document.location.host + "/EDotXPressHtml/brlgen.do";
    var edotViewerURL  = document.location.protocol + "//" + document.location.host + "/EDotXPressHtml/viewer/braille_viewer.html";
    var edotDocSvcURL  = document.location.protocol + "//" + document.location.host + "/EDotXPressHtml/doc2brlgen.do"; // 선택 기능
    // web URL에 따라 report URL 생성(선택 기능)
    function getEdotReportURL()
    {
        var reportURL = "/<report>/<report_export_brf>.jsp"; // report jsp invoker URL
        /*
        if (edotHtmlSvcURL.toLowerCase().includes("//개발.com"))      reportURL = "https://개발.com" + reportURL;
        else if (edotHtmlSvcURL.toLowerCase().includes("//검증.com")) reportURL = "https://검증.com" + reportURL;
        else if (edotHtmlSvcURL.toLowerCase().includes("//운영.com")) reportURL = "https://운영.com" + reportURL;
        */
        console.log("[edotxpress-common] reportURL: " + reportURL);
        return reportURL;
    }
    
    
    //----------------------------------------------------------------------
    // 웹페이지 점역 API
    //----------------------------------------------------------------------    
    /**
     * @brief   현재 페이지 또는 startNode에서 점자속성이 부여된 element를 찾아 점역하고 점자파일로 내려받는다.
     * @details 
     * @param   fileType    내려받을 점자파일 종류 선택(brl/brf)
     * @param   fileTitle   확장자를 제외한 저장할 점자파일 제목
     * @param   startNode   검색할 element 객체 또는 element 선택자, 생략하면 현재 페이지 전체 검색(페이지에서 표나 대화상자처럼 특정 영역를 점역할 경우)
     * @param   brlConf     점자속성 설정 객체
     */
    function exportBrl(fileType, fileTitle, startNode, brlConf)
    {
        if (!atsoft.util.misc.isEmpty(brlConf))  
            eDotConfig.applyBrlConf(window, brlConf, false);

        var docData = atsoft.edotxpress.HtmlParser.parseHtml(startNode);
        if (docData != null)
        {
            var invoker = new atsoft.edotxpress.EDotServerInvoker(edotHtmlSvcURL);
            invoker.addParameter("tag_record",  docData  );
            invoker.addParameter("export_type", fileType ); // btag, brl, brf, xls
            invoker.addParameter("export_name", fileTitle); // 확장자를 제외한 저장할 파일명

            invoker.invoke(); // cf. invoker.invoke(errorCallback);
        }
        else
            alert(atsoft.errorManager.getErrorMsg("[brl 파일 생성 실패]"));
    }
    /* 오류 발생시 상세 메시지 대신 간단한 메시지를 출력할 경우
    function errorCallback(errMgr)
    {
        var msg = errMgr.getErrorMsg("[brl 파일 생성 실패(app 재정의된 오류 메시지)]"); // cf. errMgr.getErrorCode()   
        alert(msg);
    }
    */


    /**
     * @brief   현재 페이지 또는 startNode에서 점자속성이 부여된 element를 찾아 점역하고 점자뷰어로 보여준다.
     * @details 현재 페이지와 점자뷰어 도메인이 서로 달라도 CORS 오류가 발생하지 않는다.
     * @param   fileTitle   확장자를 제외한 저장할 점자파일 제목
     * @param   startNode   검색할 element 객체 또는 element 선택자, 생략하면 현재 페이지 전체 검색(페이지에서 표나 대화상자처럼 특정 영역를 점역할 경우)
     * @param   brlConf     점자속성 설정 객체
     */ 
	var popupWnd = null;
	var popupParam = {};
    function openBrlViewer(fileTitle, startNode, brlConf)
    {
        if (!atsoft.util.misc.isEmpty(brlConf))  
            eDotConfig.applyBrlConf(window, brlConf, false);

        if (popupWnd != null)
            popupWnd.close();
                        
        var docData = atsoft.edotxpress.HtmlParser.parseHtml(startNode);
        if (docData != null)
        {
            var invoker = new atsoft.edotxpress.EDotServerInvoker(edotHtmlSvcURL);
            invoker.addParameter("tag_record",  docData);
            invoker.addParameter("export_type", "brf"  ); // only brf
            popupParam.invoker   = invoker;
            popupParam.brlData   = null;
            popupParam.fileTitle = fileTitle;
            // [순서2] 팝업창 실행
            popupWnd = atsoft.util.window.popup(edotViewerURL, "_blank", 900, 600, "resizable=yes, scrollbars=yes");            
        }
        else
            alert(atsoft.errorManager.getErrorMsg("[brl 파일 생성 실패]"));
    }
    
    // [순서5] 팝업창으로부터 요청 메시지를 받으면 데이터 전달
    function receiveMessage(event)
    {
        if (event.data.cmd === "edot-request-data")
        {
            popupParam.cmd = "edot-response-data";
            if (popupWnd != null)
                popupWnd.postMessage(popupParam, "*");
        }
    }    
    
    // [순서1] 팝업창으로부터 받을 이벤트 등록
    window.addEventListener("message", receiveMessage, false);
    
    
    
    
    
    //----------------------------------------------------------------------
    // 첨부파일 점역 API
    //----------------------------------------------------------------------
    /**
     * @brief   첨부파일을 점역하고 점자파일로 내려받는다.
     * @param   fileType    내려받을 점자파일 종류 선택(brl/brf)
     * @param   fileTitle   확장자를 제외한 저장할 점자파일 제목
     * @param   sysType     등록된 저장소 타입(u/f)
     * @param   sysIndex    등록된 저장소 인덱스
     * @param   sysPath     저장소에서 파일 위치
     * @param   sysfile     저장소에 있는 파일명
     */
    function exportDoc2Brl(fileType, fileTitle, sysType, sysIndex, sysPath, sysfile)
    {
        var invoker = new atsoft.edotxpress.EDotServerInvoker(edotDocSvcURL);
        invoker.addParameter("opcode",      "200");
        invoker.addParameter("sys_type",    sysType);
        invoker.addParameter("sys_index",   sysIndex);
        invoker.addParameter("sys_path",    sysPath == null ? "" : sysPath); // 값이 undefined or null
        invoker.addParameter("sys_file",    sysfile);
        invoker.addParameter("export_type", fileType ); // btag, brl, brf
        invoker.addParameter("export_name", fileTitle); // 확장자를 제외한 저장할 파일명

        invoker.invoke(); // cf. invoker.invoke(errorCallback);
    }

    /**
     * @brief   첨부파일을 점역하고 점자뷰어로 보여준다.
     * @param   fileTitle   확장자를 제외한 저장할 점자파일 제목
     * @param   sysType     등록된 저장소 타입(u/f)
     * @param   sysIndex    등록된 저장소 인덱스   
     * @param   sysPath     저장소에서 파일 위치
     * @param   sysfile     저장소에 있는 파일명
     */
    function openDoc2BrlViewer(fileTitle, sysType, sysIndex, sysPath, sysfile)
    {
        if (popupWnd != null)
            popupWnd.close();
                        
        var invoker = new atsoft.edotxpress.EDotServerInvoker(edotDocSvcURL);
        invoker.addParameter("opcode",      "200");
        invoker.addParameter("sys_type",    sysType);
        invoker.addParameter("sys_index",   sysIndex);
        invoker.addParameter("sys_path",    sysPath == null ? "" : sysPath); // 값이 undefined or null
        invoker.addParameter("sys_file",    sysfile);
        invoker.addParameter("export_type", "brf"); // only brf
        popupParam.invoker   = invoker;
        popupParam.brlData   = null;
        popupParam.fileTitle = fileTitle;
        
        // 팝업창 실행
        popupWnd = atsoft.util.window.popup(edotViewerURL, "_blank", 900, 600, "resizable=yes, scrollbars=yes");
    }
    
    
    //----------------------------------------------------------------------
    // 리포트 점역 API
    //----------------------------------------------------------------------
    /**
     * @brief   서드파티 모듈을 이용하여 <form> 태그로 전달된 서식 정보로 생성된 보고서 파일을 점역하고 점자파일로 내려받는다.
     * @details EDotXPressHtml Client와 서버측 서드파티 다운로드 모듈을 이용하여 파일을 내려받는다.
     * @param   fileName    확장자까지 포함된 저장할 점자파일명(e.g. test.brf)
     * @param   formSelector서식 정보가 포함된 <form> 태그의 선택자
     */      
    function exportReport2Brl(formSelector, fileName)
    {
        // <form> 데이터를 인코딩된 post 파라미터로 변경
        var frmNode  = atsoft.util.misc.isEmpty(formSelector) ? null : document.querySelector(formSelector);
        var frmParam = (frmNode == null) ? "" : new URLSearchParams(new FormData(frmNode)).toString();

        var invoker = new atsoft.edotxpress.EDotServerInvoker(getEdotReportURL());
        invoker.addParameter("opcode",      "400");
        invoker.addParameter("export_file", fileName); // 확장자까지 포함된 저장할 파일명
        if (frmParam.length > 0)
            invoker.addParameter("post_param",  frmParam);         
        invoker.invoke();
    }
    
    /**
     * @brief   서드파티 모듈을 이용하여 <form> 태그로 전달된 서식 정보로 생성된 보고서 파일을 점역하고 점자뷰어로 보여준다.
     * @details EDotXPressHtml Client와 서버측 서드파티 다운로드 모듈을 이용하여 파일을 내려받는다.
     * @param   fileName    확장자까지 포함된 저장할 점자파일명(e.g. test.brf)
     * @param   formSelector서식 정보가 포함된 <form> 태그의 선택자
     */    
    function openReport2BrlViewer(formSelector, fileName)
    {
        if (popupWnd != null)
            popupWnd.close();
                     
        // <form> 데이터를 인코딩된 post 파라미터로 변경
        var frmNode  = atsoft.util.misc.isEmpty(formSelector) ? null : document.querySelector(formSelector);
        var frmParam = (frmNode == null) ? "" : new URLSearchParams(new FormData(frmNode)).toString();
     
        var invoker = new atsoft.edotxpress.EDotServerInvoker(getEdotReportURL());
        invoker.addParameter("opcode",     "400");
        if (frmParam.length > 0)
            invoker.addParameter("post_param", frmParam); 
        popupParam.invoker   = invoker;
        popupParam.brlData   = null;
        popupParam.fileTitle = fileName; 

        // 점자뷰어에서 서드파티 다운로드 모듈 호출
        popupWnd = atsoft.util.window.popup(edotViewerURL, "eDotXPress Viewer", 900, 600, "resizable=yes, scrollbars=yes");            
    }
    // END 점자 생성 함수
